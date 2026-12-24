import datetime as dt_mod
import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict

import pb2 as pb
from cache import CacheKeys, RedisCache
from connection_pool import MT5ConnectionPool
from mt5_constants import (
    MT5_COMMENT_MAX_CHARS,
    MT5_VOLUME_EXT_RATIO,
    MT5_VOLUME_EXT_SCALE,
    MT5_VOLUME_SCALE,
    MT_RET_ERR_NOTFOUND,
    ORDER_FILL_FOK,
    ORDER_TIME_GTC,
    ORDER_TYPE_BUY,
    ORDER_TYPE_SELL,
    POSITION_ACTION_BUY,
    POSITION_ACTION_SELL,
    TA_DEALER_POS_EXECUTE,
)
from mt5_timeout import MT5TimeoutError, mt5_call_with_timeout
from mt5_utils import (
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    SUCCESS,
    get_current_timestamp,
    get_mt5_error_code,
    get_mt5_error_message,
    lots_to_volume,
    mt5_error,
)
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from .trade_service import TradeService

logger = logging.getLogger(__name__)


def copy_comment(master_login: int, master_position_ticket: int) -> str:
    return f"copy:{master_login}:{master_position_ticket}"


def copy_close_volume_int(position_volume_int: int, volume_lots: float) -> int:
    if volume_lots <= 0:
        return position_volume_int
    volume_int = lots_to_volume(volume_lots)
    return min(volume_int, position_volume_int) if volume_int >= 100 else 100


def copy_follower_volume_int(master_volume_lots: float, multiplier: float, fixed_volume_lots: float) -> int:
    volume = fixed_volume_lots if fixed_volume_lots > 0 else master_volume_lots * multiplier
    volume_int = lots_to_volume(volume)
    return volume_int if volume_int >= 100 else 100


class BatchTradeService(BaseService, rpc.MT5ManagerServicer):
    METHODS = [
        "BatchSendOrders",
        "BatchCancelOrders",
        "BatchClosePositions",
        "CopyTrade",
        "CopyClose",
    ]

    DEFAULT_TIMEOUT = 20.0

    def __init__(self, pool: MT5ConnectionPool, max_workers: int = None, cache: "RedisCache | None" = None):
        super().__init__(pool)
        self._cache = cache
        self._trade = TradeService(pool, cache=cache)

        if max_workers is None:
            max_workers = min(10, max(2, self._pool.max_connections // 2))

        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info(
            "BatchTradeService initialized with %d methods, max_workers=%d (pool_size=%d), cache=%s",
            len(self.METHODS),
            max_workers,
            self._pool.max_connections,
            cache_status,
        )

    def shutdown(self):
        logger.info("Shutting down BatchTradeService executor...")
        self.executor.shutdown(wait=True)
        super().shutdown()

    def _invalidate_user_cache(self, login: int):
        if not login or login <= 0:
            return
        if self._cache and self._cache.enabled:
            try:
                today_str = dt_mod.datetime.fromtimestamp(time.time(), tz=dt_mod.timezone.utc).strftime("%Y%m%d")
                self._cache.delete_many(
                    [
                        CacheKeys.user(login),
                        CacheKeys.account(login),
                        CacheKeys.open_orders(login),
                        CacheKeys.positions(login),
                        CacheKeys.deals_daily(login, today_str),
                        CacheKeys.history_orders_daily(login, today_str),
                    ]
                )
                logger.debug("Invalidated cache for user %d", login)
            except Exception as e:
                logger.warning("Failed to invalidate user cache for %d: %s", login, e)

    def BatchClosePositions(self, request, context):
        start_time = time.time()

        if not request.position_tickets:
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="position_tickets 列表为空",
                time_now=get_current_timestamp(),
            )

        position_tickets = list(request.position_tickets)
        if (
            request.login <= 0
            or len(set(position_tickets)) != len(position_tickets)
            or any(p <= 0 for p in position_tickets)
            or not math.isfinite(request.volume_lots)
            or request.volume_lots < 0
        ):
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="无效或重复的平仓参数", time_now=get_current_timestamp()
            )
        logger.info(
            "BatchClosePositions: login=%s count=%d position_tickets=%s",
            request.login,
            len(position_tickets),
            position_tickets,
        )

        positions_map: Dict[int, Any] = {}
        try:
            with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                api = conn_wrapper.api

                positions = mt5_call_with_timeout(
                    lambda: api.PositionRequestByTickets(position_tickets),
                    timeout=10,
                    operation="PositionRequestByTickets",
                )

                if positions:
                    for pos in positions:
                        positions_map[pos.Position] = pos

                logger.info(
                    "BatchClosePositions: fetched %d/%d positions from MT5", len(positions_map), len(position_tickets)
                )
        except MT5TimeoutError as e:
            logger.error("BatchClosePositions: fetch positions timeout: %s", e)
            return self._timeout_error_response("BatchClosePositions", str(e))
        except Exception as e:
            logger.error("BatchClosePositions: failed to fetch positions: %s", e)
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"获取仓位信息失败: {e}",
                time_now=get_current_timestamp(),
            )

        results = []
        success_count = 0
        failed_count = 0

        def close_single_position(position_ticket: int, position_info: Any):
            def _do_close():
                with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                    api = conn_wrapper.api

                    close_type = ORDER_TYPE_SELL
                    if int(position_info.Action) == POSITION_ACTION_SELL:
                        close_type = ORDER_TYPE_BUY

                    close_volume = (
                        position_info.Volume
                        if position_info.Volume
                        else int(position_info.VolumeExt // MT5_VOLUME_EXT_RATIO)
                    )
                    close_volume_ext = (
                        position_info.VolumeExt if position_info.VolumeExt else close_volume * MT5_VOLUME_EXT_RATIO
                    )

                    if request.volume_lots:
                        requested_ext = lots_to_volume(request.volume_lots, MT5_VOLUME_EXT_SCALE)
                        if requested_ext <= 0 or requested_ext > close_volume_ext:
                            raise ValueError("平仓量超出持仓范围")
                        close_volume_ext = requested_ext
                        close_volume = lots_to_volume(request.volume_lots)

                    deal_fields = {
                        "Action": TA_DEALER_POS_EXECUTE,
                        "TypeFill": ORDER_FILL_FOK,
                        "TypeTime": ORDER_TIME_GTC,
                        "Login": request.login,
                        "Symbol": position_info.Symbol,
                        "Type": close_type,
                        "Volume": close_volume,
                        "VolumeExt": close_volume_ext,
                        "PriceOrder": 0,
                        "Position": position_ticket,
                        "Comment": f"BatchClose pos {position_ticket}",
                    }

                    send_result = api.dealer_send(deal_fields, wait_timeout=10.0, _timeout=15.0)

                    if send_result.status == "send_failed":
                        error_msg = get_mt5_error_message(mt5_error())
                        raise Exception(f"DealerSend failed: {error_msg}")

                    if send_result.status == "wait_timeout":
                        raise Exception("平仓超时")

                    if send_result.status == "sink_exception":
                        raise Exception(send_result.message)

                    from dealer_batch import enrich_close_deal_settlements

                    settlement = dict(
                        login=request.login,
                        order_ticket=getattr(send_result, "order_ticket", 0),
                        deal_ticket=getattr(send_result, "deal_ticket", 0),
                        volume_ext=close_volume_ext,
                    )
                    enrich_close_deal_settlements(api, [settlement])
                    profit = settlement.get("profit", 0.0)

                    return pb.BatchClosePositionsResponse.CloseResult(
                        position_ticket=position_ticket,
                        deal_ticket=settlement["deal_ticket"],
                        success=True,
                        error="",
                        profit=profit,
                        profit_confirmed=settlement.get("profit_confirmed", False),
                    )

            try:
                return _do_close()
            except Exception as e:
                logger.warning("Close position %s failed: %s", position_ticket, e)
                return pb.BatchClosePositionsResponse.CloseResult(
                    position_ticket=position_ticket,
                    success=False,
                    error=str(e),
                    profit=0.0,
                )

        futures = {}
        for pos_ticket in position_tickets:
            if pos_ticket in positions_map and positions_map[pos_ticket].Login == request.login:
                future = self.executor.submit(close_single_position, pos_ticket, positions_map[pos_ticket])
                futures[future] = pos_ticket
            else:
                results.append(
                    pb.BatchClosePositionsResponse.CloseResult(
                        position_ticket=pos_ticket,
                        success=False,
                        error=f"Position {pos_ticket} not found",
                        profit=0.0,
                    )
                )
                failed_count += 1

        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.success:
                success_count += 1
            else:
                failed_count += 1

        elapsed = time.time() - start_time
        logger.info(
            "BatchClosePositions completed: success=%d failed=%d elapsed=%.3fs", success_count, failed_count, elapsed
        )

        if success_count > 0 and request.login:
            self._invalidate_user_cache(request.login)

        return pb.BatchClosePositionsResponse(
            ret_code=SUCCESS if success_count else ERROR_GENERIC,
            ret_msg=f"批量平仓完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=pb.BatchClosePositionsResponse.Result(results=results),
        )

    @staticmethod
    def _validate_followers(request, *, lots_value: float):
        followers = request.follower_logins
        if request.master_login <= 0 or not followers or any(login <= 0 for login in followers):
            raise ValueError("必须指定主账户和跟随账户")
        if request.master_login in followers or len(set(followers)) != len(followers):
            raise ValueError("跟随账户不能重复或包含主账户")
        if not math.isfinite(lots_value) or lots_value < 0:
            raise ValueError("跟随手数无效")
        if len(copy_comment(request.master_login, request.master_position_ticket)) > MT5_COMMENT_MAX_CHARS:
            raise ValueError("跟随持仓标识超出 MT5 备注长度限制")

    def _positions(self, login: int):
        with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn:
            rows = conn.api.PositionRequest(login)
            if not isinstance(rows, (list, tuple)):
                if get_mt5_error_code(mt5_error()) == MT_RET_ERR_NOTFOUND:
                    return []
                raise RuntimeError("无法确认账户持仓")
            return [p for p in rows if p.Login == login]

    def _copy_source(self, request):
        if request.direction not in ("", "same", "reverse"):
            raise ValueError("不支持的跟单方向")
        if not math.isfinite(request.volume_multiplier) or request.volume_multiplier < 0:
            raise ValueError("跟单倍数无效")
        if request.master_position_ticket < 0:
            raise ValueError("主持仓编号无效")
        if not request.master_position_ticket:
            if not request.symbol:
                raise ValueError("请指定主持仓或交易品种")
            return request.symbol, 0.01, "buy"

        positions = self._positions(request.master_login)
        source = next((p for p in positions if p.Position == request.master_position_ticket), None)
        if source is None:
            raise ValueError("主账户没有该持仓，已取消跟单")
        if request.symbol and request.symbol != source.Symbol:
            raise ValueError("指定品种与主持仓不匹配")
        if source.VolumeExt <= 0 or source.Action not in (POSITION_ACTION_BUY, POSITION_ACTION_SELL):
            raise ValueError("主持仓方向或手数无效")
        return (
            source.Symbol,
            source.VolumeExt / float(MT5_VOLUME_EXT_SCALE),
            "sell" if source.Action == POSITION_ACTION_SELL else "buy",
        )

    def _copy_results(self, followers, submit):
        def run(login):
            try:
                return submit(login)
            except Exception as exc:
                logger.exception("Follower operation failed for login=%s", login)
                return pb.CopyTradeResponse.CopyResult(follower_login=login, success=False, error=str(exc))

        results = list(self.executor.map(run, followers))
        successes = sum(item.success for item in results)
        return pb.CopyTradeResponse(
            ret_code=SUCCESS if successes else ERROR_GENERIC,
            ret_msg=f"跟随操作成功 {successes}，失败 {len(results) - successes}",
            time_now=get_current_timestamp(),
            result=pb.CopyTradeResponse.Result(results=results),
        )

    def CopyTrade(self, request, context):
        try:
            self._validate_followers(request, lots_value=request.fixed_volume_lots)
            symbol, master_lots, side = self._copy_source(request)
            if request.direction == "reverse":
                side = "buy" if side == "sell" else "sell"
            volume = copy_follower_volume_int(master_lots, request.volume_multiplier, request.fixed_volume_lots)
        except ValueError as exc:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg=str(exc), time_now=get_current_timestamp()
            )
        except Exception as exc:
            return pb.CopyTradeResponse(ret_code=ERROR_GENERIC, ret_msg=str(exc), time_now=get_current_timestamp())

        comment = (
            copy_comment(request.master_login, request.master_position_ticket)
            if request.master_position_ticket
            else f"Copy from {request.master_login}"
        )

        def submit(login):
            order = pb.SendOrderRequest(
                login=login,
                symbol=symbol,
                volume_lots=volume / float(MT5_VOLUME_SCALE),
                order_type=side,
                comment=comment,
            )
            response = self._trade.SendOrder(order, context)
            return pb.CopyTradeResponse.CopyResult(
                follower_login=login,
                order_ticket=response.result.order_ticket,
                success=response.ret_code == SUCCESS,
                error=response.ret_msg if response.ret_code else "",
            )

        return self._copy_results(request.follower_logins, submit)

    def CopyClose(self, request, context):
        try:
            self._validate_followers(request, lots_value=request.volume_lots)
            if request.master_position_ticket <= 0:
                raise ValueError("必须指定主持仓")
        except ValueError as exc:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg=str(exc), time_now=get_current_timestamp()
            )

        comment = copy_comment(request.master_login, request.master_position_ticket)

        def submit(login):
            positions = [p for p in self._positions(login) if p.Comment == comment]
            if not positions:
                raise ValueError("未找到对应跟单持仓")
            first_order = 0
            for pos in positions:
                volume_lots = (
                    copy_close_volume_int(pos.Volume, request.volume_lots) / float(MT5_VOLUME_SCALE)
                    if request.volume_lots
                    else 0.0
                )
                close = pb.ClosePositionRequest(login=login, position_ticket=pos.Position, volume_lots=volume_lots)
                response = self._trade.ClosePosition(close, context)
                if response.ret_code != SUCCESS:
                    return pb.CopyTradeResponse.CopyResult(
                        follower_login=login,
                        success=False,
                        order_ticket=first_order,
                        error=f"持仓 {pos.Position} 未确认平仓，后续操作已停止。{response.ret_msg}",
                    )
                first_order = first_order or response.result.order_ticket
            return pb.CopyTradeResponse.CopyResult(follower_login=login, order_ticket=first_order, success=True)

        return self._copy_results(request.follower_logins, submit)

    def BatchSendOrders(self, request, context):
        start_time = time.time()

        if not request.orders:
            return pb.BatchSendOrdersResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="orders 列表为空",
                time_now=get_current_timestamp(),
            )

        logger.info("BatchSendOrders: count=%d", len(request.orders))

        def send_single_order(order):
            # 超时无法证明订单未执行，禁止自动重发。
            response = self._trade.SendOrder(order, context)
            return pb.BatchSendOrdersResponse.OrderResult(
                order_ticket=response.result.order_ticket,
                deal_ticket=response.result.deal_ticket,
                success=response.ret_code == SUCCESS,
                error=response.ret_msg if response.ret_code else "",
            )

        results = list(self.executor.map(send_single_order, request.orders))
        success_count = sum(item.success for item in results)
        failed_count = len(results) - success_count
        elapsed = time.time() - start_time
        logger.info(
            "BatchSendOrders completed: success=%d failed=%d elapsed=%.3fs", success_count, failed_count, elapsed
        )

        return pb.BatchSendOrdersResponse(
            ret_code=SUCCESS if success_count else ERROR_GENERIC,
            ret_msg=f"批量下单完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=pb.BatchSendOrdersResponse.Result(results=results),
        )

    def BatchCancelOrders(self, request, context):
        order_tickets = list(request.order_tickets)
        if not order_tickets or len(set(order_tickets)) != len(order_tickets) or any(t <= 0 for t in order_tickets):
            return pb.BatchCancelOrdersResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="order_tickets 为空、无效或重复",
                time_now=get_current_timestamp(),
            )

        def cancel(order_ticket):
            order = pb.CancelOrderRequest(login=getattr(request, "login", 0), order_ticket=order_ticket)
            result = self._trade.CancelOrder(order, context)
            return pb.BatchCancelOrdersResponse.CancelResult(
                order_ticket=order_ticket,
                success=result.ret_code == SUCCESS,
                error=result.ret_msg if result.ret_code else "",
            )

        results = list(self.executor.map(cancel, order_tickets))
        successes = sum(row.success for row in results)
        return pb.BatchCancelOrdersResponse(
            ret_code=SUCCESS if successes else ERROR_GENERIC,
            ret_msg=f"批量撤单成功 {successes}，失败 {len(order_tickets) - successes}",
            time_now=get_current_timestamp(),
            result=pb.BatchCancelOrdersResponse.Result(results=results),
        )
