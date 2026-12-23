import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict

import MT5Manager as mt5manager
import pb2 as pb
from cache import CacheKeys, RedisCache
from connection_pool import MT5ConnectionPool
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


def copy_comment(master_login: int, master_position: int) -> str:
    return f"copy:{master_login}:{master_position}"


def copy_close_volume_int(position_volume_int: int, lots: float) -> int:
    if lots <= 0:
        return position_volume_int
    volume_int = lots_to_volume(lots)
    return min(volume_int, position_volume_int) if volume_int >= 100 else 100


def copy_follower_volume_int(master_volume: float, multiplier: float, lots: float) -> int:
    volume = lots if lots > 0 else master_volume * multiplier
    volume_int = lots_to_volume(volume)
    return volume_int if volume_int >= 100 else 100


class AsyncTradeService(BaseService, rpc.MT5ManagerServicer):
    METHODS = [
        "BatchClosePositions",
        "CopyTrade",
        "CopyClose",
        "BatchSendOrders",
        "BatchDeleteOrders",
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
            "AsyncTradeService initialized with %d methods, max_workers=%d (pool_size=%d), cache=%s",
            len(self.METHODS),
            max_workers,
            self._pool.max_connections,
            cache_status,
        )

    def shutdown(self):
        logger.info("Shutting down AsyncTradeService executor...")
        self.executor.shutdown(wait=True)
        super().shutdown()

    def _invalidate_user_cache(self, login: int):
        import datetime

        if not login or login <= 0:
            return
        if self._cache and self._cache.enabled:
            try:
                self._cache.delete(CacheKeys.user(login))
                self._cache.delete(CacheKeys.account(login))
                self._cache.delete(CacheKeys.orders(login, "Opened"))
                self._cache.delete(CacheKeys.orders(login, "PendingOnly"))
                self._cache.delete(CacheKeys.positions(login))
                import time as time_mod

                today_str = datetime.datetime.utcfromtimestamp(time_mod.time()).strftime("%Y%m%d")
                self._cache.delete(CacheKeys.deals_daily(login, today_str))
                self._cache.delete(CacheKeys.orders_history_daily(login, today_str))
                logger.debug("Invalidated cache for user %d (incl. deals/orders_history)", login)
            except Exception as e:
                logger.warning("Failed to invalidate user cache for %d: %s", login, e)
        try:
            from .query_service import (
                _orders_opened_cache,
                _orders_opened_cache_lock,
                _orders_pending_cache,
                _orders_pending_cache_lock,
            )

            with _orders_opened_cache_lock:
                _orders_opened_cache.pop(login, None)
            with _orders_pending_cache_lock:
                _orders_pending_cache.pop(login, None)
        except Exception as e:
            logger.debug("Failed to clear memory cache for %d: %s", login, e)

    def BatchClosePositions(self, request, context):
        start_time = time.time()

        if not request.positions:
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="positions 列表为空",
                time_now=get_current_timestamp(),
            )

        position_ids = list(request.positions)
        if (
            request.login <= 0
            or len(set(position_ids)) != len(position_ids)
            or any(p <= 0 for p in position_ids)
            or not math.isfinite(request.volume)
            or request.volume < 0
        ):
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="无效或重复的平仓参数", time_now=get_current_timestamp()
            )
        logger.info(
            "BatchClosePositions: user=%s count=%d positions=%s", request.login, len(position_ids), position_ids
        )

        positions_map: Dict[int, Any] = {}
        try:
            with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                api = conn_wrapper.api

                positions = mt5_call_with_timeout(
                    lambda: api.PositionRequestByTickets(position_ids), timeout=10, operation="PositionRequestByTickets"
                )

                if positions:
                    for pos in positions:
                        positions_map[pos.Position] = pos

                logger.info(
                    "BatchClosePositions: fetched %d/%d positions from MT5", len(positions_map), len(position_ids)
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

        def close_single_position(position_id: int, position_info: Any):

            def _do_close():
                with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                    api = conn_wrapper.api

                    close_type = mt5manager.MTOrder.EnOrderType.OP_SELL
                    if position_info.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
                        close_type = mt5manager.MTOrder.EnOrderType.OP_BUY

                    close_volume = (
                        position_info.Volume if position_info.Volume else int(position_info.VolumeExt / 10000)
                    )
                    close_volume_ext = position_info.VolumeExt if position_info.VolumeExt else close_volume * 10000

                    if request.volume:
                        requested = lots_to_volume(request.volume, 100000000)
                        if requested <= 0 or requested > close_volume_ext:
                            raise ValueError("平仓量超出持仓范围")
                        close_volume_ext = requested
                        close_volume = lots_to_volume(request.volume)

                    deal_fields = {
                        "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE),
                        "TypeFill": int(mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
                        "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
                        "Login": request.login,
                        "Symbol": position_info.Symbol,
                        "Type": int(close_type),
                        "Volume": close_volume,
                        "VolumeExt": close_volume_ext,
                        "PriceOrder": 0,
                        "Position": position_id,
                        "Comment": f"BatchClose pos {position_id}",
                    }

                    send_result = api.dealer_send(deal_fields, wait_timeout=10.0, _timeout=15.0)

                    if send_result.status == "send_failed":
                        error_msg = get_mt5_error_message(mt5_error())
                        raise Exception(f"DealerSend failed: {error_msg}")

                    if send_result.status == "wait_timeout":
                        raise Exception("平仓超时")

                    if send_result.status == "sink_exception":
                        raise Exception(send_result.message)

                    from dealer_batch import close_evidence

                    evidence = dict(
                        login=request.login,
                        order_id=getattr(send_result, "order_id", 0),
                        deal_id=getattr(send_result, "deal_id", 0),
                        volume_ext=close_volume_ext,
                    )
                    close_evidence(api, [evidence])
                    profit = evidence.get("profit", 0)

                    return pb.BatchClosePositionsResponse.CloseResult(
                        position=position_id,
                        success=True,
                        error="",
                        profit=profit,
                        deal_id=evidence["deal_id"],
                        profit_confirmed=evidence.get("profit_confirmed", False),
                    )

            try:
                return _do_close()
            except Exception as e:
                logger.warning("Close position %s failed: %s", position_id, e)
                return pb.BatchClosePositionsResponse.CloseResult(
                    position=position_id,
                    success=False,
                    error=str(e),
                    profit=0.0,
                )

        futures = {}
        for pos_id in position_ids:
            if pos_id in positions_map and positions_map[pos_id].Login == request.login:
                future = self.executor.submit(close_single_position, pos_id, positions_map[pos_id])
                futures[future] = pos_id
            else:
                results.append(
                    pb.BatchClosePositionsResponse.CloseResult(
                        position=pos_id,
                        success=False,
                        error=f"Position {pos_id} not found",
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

        result = pb.BatchClosePositionsResponse.Result(
            results=results,
        )

        return pb.BatchClosePositionsResponse(
            ret_code=SUCCESS if success_count else ERROR_GENERIC,
            ret_msg=f"批量平仓完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )

    @staticmethod
    def _validate_followers(request):
        followers = request.follower_logins
        if request.master_login <= 0 or not followers or any(login <= 0 for login in followers):
            raise ValueError("必须指定主账户和跟随账户")
        if request.master_login in followers or len(set(followers)) != len(followers):
            raise ValueError("跟随账户不能重复或包含主账户")
        if not math.isfinite(request.lots) or request.lots < 0:
            raise ValueError("跟随手数无效")
        if len(copy_comment(request.master_login, request.master_position)) > 31:
            raise ValueError("跟随持仓标识超出 MT5 备注长度限制")

    def _positions(self, login):
        with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn:
            rows = conn.api.PositionRequest(login)
            if not isinstance(rows, (list, tuple)):
                if get_mt5_error_code(mt5_error()) == 13:
                    return []
                raise RuntimeError("无法确认账户持仓")
            return [p for p in rows if p.Login == login]

    def _copy_source(self, request):
        if request.direction not in ("", "same", "reverse"):
            raise ValueError("不支持的跟单方向")
        if not math.isfinite(request.volume_multiplier) or request.volume_multiplier < 0:
            raise ValueError("跟单倍数无效")
        if request.master_position < 0:
            raise ValueError("主持仓编号无效")
        if not request.master_position:
            if not request.symbol:
                raise ValueError("请指定主持仓或交易品种")
            return request.symbol, 0.01, "buy"

        positions = self._positions(request.master_login)
        source = next((p for p in positions if p.Position == request.master_position), None)
        if source is None:
            raise ValueError("主账户没有该持仓，已取消跟单")
        if request.symbol and request.symbol != source.Symbol:
            raise ValueError("指定品种与主持仓不匹配")
        if source.VolumeExt <= 0 or source.Action not in (0, 1):
            raise ValueError("主持仓方向或手数无效")
        return source.Symbol, source.VolumeExt / 100_000_000, "sell" if source.Action == 1 else "buy"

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
            self._validate_followers(request)
            symbol, master_lots, side = self._copy_source(request)
            if request.direction == "reverse":
                side = "buy" if side == "sell" else "sell"
            volume = copy_follower_volume_int(master_lots, request.volume_multiplier, request.lots)
        except ValueError as exc:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg=str(exc), time_now=get_current_timestamp()
            )
        except Exception as exc:
            return pb.CopyTradeResponse(ret_code=ERROR_GENERIC, ret_msg=str(exc), time_now=get_current_timestamp())

        comment = (
            copy_comment(request.master_login, request.master_position)
            if request.master_position
            else f"Copy from {request.master_login}"
        )

        def submit(login):
            order = pb.SendOrderRequest(login=login, symbol=symbol, volume=volume / 10000, type=side, comment=comment)
            response = self._trade.SendOrder(order, context)
            return pb.CopyTradeResponse.CopyResult(
                follower_login=login,
                order_id=response.result.order_id,
                success=response.ret_code == SUCCESS,
                error=response.ret_msg if response.ret_code else "",
            )

        return self._copy_results(request.follower_logins, submit)

    def CopyClose(self, request, context):
        try:
            self._validate_followers(request)
            if request.master_position <= 0:
                raise ValueError("必须指定主持仓")
        except ValueError as exc:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg=str(exc), time_now=get_current_timestamp()
            )

        comment = copy_comment(request.master_login, request.master_position)

        def submit(login):
            positions = [p for p in self._positions(login) if p.Comment == comment]
            if not positions:
                raise ValueError("未找到对应跟单持仓")
            first_order = 0
            for pos in positions:
                volume = copy_close_volume_int(pos.Volume, request.lots) / 10000 if request.lots else 0
                close = pb.ClosePositionRequest(login=login, position=pos.Position, volume=volume)
                response = self._trade.ClosePosition(close, context)
                if response.ret_code != SUCCESS:
                    return pb.CopyTradeResponse.CopyResult(
                        follower_login=login,
                        success=False,
                        order_id=first_order,
                        error=f"持仓 {pos.Position} 未确认平仓，后续操作已停止。{response.ret_msg}",
                    )
                first_order = first_order or response.result.order_id
            return pb.CopyTradeResponse.CopyResult(follower_login=login, order_id=first_order, success=True)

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
                order_id=response.result.order_id,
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

        result = pb.BatchSendOrdersResponse.Result(
            results=results,
        )

        return pb.BatchSendOrdersResponse(
            ret_code=SUCCESS if success_count else ERROR_GENERIC,
            ret_msg=f"批量下单完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )

    def BatchDeleteOrders(self, request, context):
        ids = request.order_ids
        if not ids or len(set(ids)) != len(ids) or any(ticket <= 0 for ticket in ids):
            return pb.BatchDeleteOrdersResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="order_ids 为空、无效或重复", time_now=get_current_timestamp()
            )

        def cancel(ticket):
            order = pb.DeleteOrderRequest(login=getattr(request, "login", 0), order_id=ticket)
            result = self._trade.DeleteOrder(order, context)
            return pb.BatchDeleteOrdersResponse.DeleteResult(
                order_id=ticket, success=result.ret_code == SUCCESS, error=result.ret_msg if result.ret_code else ""
            )

        results = list(self.executor.map(cancel, ids))
        successes = sum(row.success for row in results)
        return pb.BatchDeleteOrdersResponse(
            ret_code=SUCCESS if successes else ERROR_GENERIC,
            ret_msg=f"批量撤单成功 {successes}，失败 {len(ids) - successes}",
            time_now=get_current_timestamp(),
            result=pb.BatchDeleteOrdersResponse.Result(results=results),
        )
