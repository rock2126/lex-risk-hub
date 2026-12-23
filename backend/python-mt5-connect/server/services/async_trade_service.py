import logging
import math
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .trade_service import TradeService
from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC,
    get_current_timestamp, get_mt5_error_code, get_mt5_error_message,
    mt5_error, get_mt5_retcode_desc, lots_to_volume
)
from cache import RedisCache, CacheKeys
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError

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
    MAX_RETRIES = 2
    RETRY_DELAY = 0.5

    def __init__(self, pool: MT5ConnectionPool, max_workers: int = None, cache: 'RedisCache | None' = None):
        super().__init__(pool)
        self._cache = cache
        self._trade = TradeService(pool, cache=cache)
        
        if max_workers is None:
            max_workers = min(10, max(2, self._pool.max_connections // 2))
        
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("AsyncTradeService initialized with %d methods, max_workers=%d (pool_size=%d), cache=%s", 
                    len(self.METHODS), max_workers, self._pool.max_connections, cache_status)
    
    def shutdown(self):
        logger.info("Shutting down AsyncTradeService executor...")
        self.executor.shutdown(wait=True)
        super().shutdown()
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        error_code = ERROR_TIMEOUT
        if method_name == "BatchClosePositions":
            return pb.BatchClosePositionsResponse(
                ret_code=error_code,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "CopyTrade":
            return pb.CopyTradeResponse(
                ret_code=error_code,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "BatchSendOrders":
            return pb.BatchSendOrdersResponse(
                ret_code=error_code,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "BatchDeleteOrders":
            return pb.BatchDeleteOrdersResponse(
                ret_code=error_code,
                ret_msg=f"连接超时: {error_msg}",
                time_now=get_current_timestamp(),
            )
        raise ValueError(f"Unknown method: {method_name}")

    def _unknown_error_response(self, method_name: str, error_msg: str):
        if method_name == "BatchClosePositions":
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "CopyTrade":
            return pb.CopyTradeResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "BatchSendOrders":
            return pb.BatchSendOrdersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        elif method_name == "BatchDeleteOrders":
            return pb.BatchDeleteOrdersResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            )
        raise ValueError(f"Unknown method: {method_name}")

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
                _orders_opened_cache, _orders_opened_cache_lock,
                _orders_pending_cache, _orders_pending_cache_lock,
            )
            with _orders_opened_cache_lock:
                _orders_opened_cache.pop(login, None)
            with _orders_pending_cache_lock:
                _orders_pending_cache.pop(login, None)
        except Exception as e:
            logger.debug("Failed to clear memory cache for %d: %s", login, e)

    def _execute_with_retry(self, operation, *args, max_retries=None, **kwargs):
        if max_retries is None:
            max_retries = self.MAX_RETRIES
        
        non_retryable_errors = [
            "not found",
            "not exist", 
            "invalid",
            "already closed",
            "insufficient",
            "trade is disabled",
            "10017",
            "market is closed",
            "10018",
            "not enough money",
            "10019",
            "only long positions allowed",
            "only short positions allowed",
            "only position closing allowed",
        ]
        
        def is_retryable(error: Exception) -> bool:
            error_msg = str(error).lower()
            for keyword in non_retryable_errors:
                if keyword in error_msg:
                    return False
            return True
        
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                return operation(*args, **kwargs)
            except Exception as e:
                last_error = e
                if not is_retryable(e):
                    logger.warning("Non-retryable error, skipping retries: %s", e)
                    break
                if attempt < max_retries:
                    logger.warning("Operation failed (attempt %d/%d): %s, retrying in %.2fs...",
                                   attempt + 1, max_retries + 1, e, self.RETRY_DELAY)
                    time.sleep(self.RETRY_DELAY)
                else:
                    logger.error("Operation failed after %d attempts: %s (type=%s)", 
                                max_retries + 1, e, type(e).__name__)
        
        raise last_error
    
    def BatchClosePositions(self, request, context):
        start_time = time.time()
        
        if not request.positions:
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="positions 列表为空",
                time_now=get_current_timestamp(),
            )
        
        position_ids = list(request.positions)
        if (request.login <= 0 or len(set(position_ids)) != len(position_ids)
                or any(p <= 0 for p in position_ids) or not math.isfinite(request.volume) or request.volume < 0):
            return pb.BatchClosePositionsResponse(ret_code=ERROR_INVALID_PARAM, ret_msg="无效或重复的平仓参数",
                                                  time_now=get_current_timestamp())
        logger.info("BatchClosePositions: user=%s count=%d positions=%s", 
                    request.login, len(position_ids), position_ids)
        
        positions_map: Dict[int, Any] = {}
        try:
            with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                api = conn_wrapper.api

                positions = mt5_call_with_timeout(
                    lambda: api.PositionRequestByTickets(position_ids),
                    timeout=10,
                    operation="PositionRequestByTickets"
                )

                if positions:
                    for pos in positions:
                        positions_map[pos.Position] = pos

                logger.info("BatchClosePositions: fetched %d/%d positions from MT5",
                            len(positions_map), len(position_ids))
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
            position_profit = float(getattr(position_info, 'Profit', 0.0))
            
            def _do_close():
                with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                    api = conn_wrapper.api

                    close_type = mt5manager.MTOrder.EnOrderType.OP_SELL
                    if position_info.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
                        close_type = mt5manager.MTOrder.EnOrderType.OP_BUY

                    close_volume = position_info.Volume if position_info.Volume else int(position_info.VolumeExt / 10000)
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

                    if send_result.retcode in (10036, 10039):
                        logger.info("BatchClose pos=%s retcode=%s (closing/closed), treating as success", position_id, send_result.retcode)
                        return pb.BatchClosePositionsResponse.CloseResult(
                            position=position_id,
                            success=True,
                            error="",
                            profit=position_profit,
                        )

                    if send_result.status == "sink_exception":
                        raise Exception(send_result.message)

                    profit = position_profit

                    return pb.BatchClosePositionsResponse.CloseResult(
                        position=position_id,
                        success=True,
                        error="",
                        profit=profit,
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
                future = self.executor.submit(
                    close_single_position, pos_id, positions_map[pos_id]
                )
                futures[future] = pos_id
            else:
                results.append(pb.BatchClosePositionsResponse.CloseResult(
                    position=pos_id,
                    success=False,
                    error=f"Position {pos_id} not found",
                    profit=0.0,
                ))
                failed_count += 1
        
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.success:
                success_count += 1
            else:
                failed_count += 1
        
        elapsed = time.time() - start_time
        logger.info("BatchClosePositions completed: success=%d failed=%d elapsed=%.3fs",
                    success_count, failed_count, elapsed)
        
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
    
    def CopyTrade(self, request, context):
        start_time = time.time()
        
        if not request.follower_logins:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="follower_logins 列表为空",
                time_now=get_current_timestamp(),
            )
        
        master_volume = 0.01
        master_type = mt5manager.MTOrder.EnOrderType.OP_BUY
        master_symbol = request.symbol
        
        if request.master_position > 0:
            try:
                with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                    api = conn_wrapper.api
                    positions = mt5_call_with_timeout(
                        lambda: api.PositionRequest(request.master_login),
                        timeout=10,
                        operation="PositionRequest"
                    )
                    for pos in (positions or []):
                        if pos.Position == request.master_position:
                            master_symbol = pos.Symbol
                            master_volume = pos.VolumeExt / 100000000.0
                            if pos.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
                                master_type = mt5manager.MTOrder.EnOrderType.OP_SELL
                            else:
                                master_type = mt5manager.MTOrder.EnOrderType.OP_BUY
                            break
            except MT5TimeoutError as e:
                logger.error("CopyTrade: get master position timeout: %s", e)
                return self._timeout_error_response("CopyTrade", str(e))
            except Exception as e:
                logger.warning("Failed to get master position %s: %s", request.master_position, e)
        
        if not master_symbol:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空：请传入 symbol 字段，或确保 master_position 存在",
                time_now=get_current_timestamp(),
            )

        if request.direction == "reverse":
            if master_type == mt5manager.MTOrder.EnOrderType.OP_BUY:
                follower_type = mt5manager.MTOrder.EnOrderType.OP_SELL
            else:
                follower_type = mt5manager.MTOrder.EnOrderType.OP_BUY
        else:
            follower_type = master_type
        
        lots = getattr(request, "lots", 0.0) or 0.0
        follower_volume_int = copy_follower_volume_int(master_volume, request.volume_multiplier, lots)

        logger.info("CopyTrade: master=%s position=%s followers=%d symbol=%s master_vol=%.2f multiplier=%.2f lots=%.2f follower_vol=%d direction=%s",
                    request.master_login, request.master_position, len(request.follower_logins),
                    master_symbol, master_volume, request.volume_multiplier, lots, follower_volume_int, request.direction)
        
        results = []
        success_count = 0
        failed_count = 0
        
        def execute_follower_trade(follower_login: int):
            
            def _do_trade():
                conn_wrapper = None
                try:
                    conn_wrapper = self._pool.acquire(timeout=self.DEFAULT_TIMEOUT)
                    follower_api = conn_wrapper.api

                    deal_fields = {
                        "Login": follower_login,
                        "Symbol": master_symbol,
                        "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE),
                        "TypeFill": int(mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
                        "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
                        "Type": int(follower_type),
                        "Volume": follower_volume_int,
                        "PriceOrder": 0,
                        "Comment": copy_comment(request.master_login, request.master_position)
                                   if request.master_position > 0 else f"Copy from {request.master_login}",
                    }

                    logger.info("CopyTrade DealerSend: follower=%s symbol=%s type=%s volume=%d",
                               follower_login, master_symbol, follower_type, follower_volume_int)

                    send_result = follower_api.dealer_send(deal_fields, wait_timeout=10.0, _timeout=15.0)

                    if send_result.status == "send_failed":
                        error_msg = get_mt5_error_message(mt5_error())
                        raise Exception(f"DealerSend failed: {error_msg}")

                    if send_result.status == "wait_timeout":
                        raise Exception("Copy trade timeout")

                    if send_result.status == "sink_exception":
                        raise Exception(send_result.message)

                    return pb.CopyTradeResponse.CopyResult(
                        follower_login=follower_login,
                        order_id=send_result.order_id,
                        success=True,
                        error="",
                    )
                    
                finally:
                    if conn_wrapper:
                        self._pool.release(conn_wrapper)
            
            try:
                return self._execute_with_retry(_do_trade)
            except Exception as e:
                logger.error("Copy trade to follower %s failed: symbol=%s type=%s volume=%d error=%s", 
                             follower_login, master_symbol, follower_type, follower_volume_int, e)
                return pb.CopyTradeResponse.CopyResult(
                    follower_login=follower_login,
                    order_id=0,
                    success=False,
                    error=str(e),
                )
        
        futures = {
            self.executor.submit(execute_follower_trade, login): login
            for login in request.follower_logins
        }
        
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.success:
                success_count += 1
            else:
                failed_count += 1
        
        elapsed = time.time() - start_time
        logger.info("CopyTrade completed: success=%d failed=%d elapsed=%.3fs",
                    success_count, failed_count, elapsed)
        
        if success_count > 0:
            for r in results:
                if r.success:
                    self._invalidate_user_cache(r.follower_login)
        
        result = pb.CopyTradeResponse.Result(
            results=results,
        )
        
        return pb.CopyTradeResponse(
            ret_code=SUCCESS,
            ret_msg=f"跟单完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def CopyClose(self, request, context):
        start_time = time.time()

        if not request.follower_logins:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="follower_logins 列表为空",
                time_now=get_current_timestamp(),
            )
        if request.master_position <= 0:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="master_position 必须提供（跟随仓按开仓 comment 定位）",
                time_now=get_current_timestamp(),
            )

        target_comment = copy_comment(request.master_login, request.master_position)
        logger.info("CopyClose: master=%s position=%s followers=%d lots=%.2f",
                    request.master_login, request.master_position,
                    len(request.follower_logins), request.lots)

        def close_follower(follower_login: int):
            def _do_close():
                with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                    api = conn_wrapper.api

                    positions = mt5_call_with_timeout(
                        lambda: api.PositionRequest(follower_login),
                        timeout=10,
                        operation="PositionRequest(copy_close)"
                    )
                    matched = [p for p in (positions or [])
                               if str(getattr(p, "Comment", "")) == target_comment]
                    if not matched:
                        return pb.CopyTradeResponse.CopyResult(
                            follower_login=follower_login,
                            order_id=0,
                            success=False,
                            error=f"未找到对应跟单持仓 (comment={target_comment})",
                        )

                    first_order_id = 0
                    for pos in matched:
                        close_type = mt5manager.MTOrder.EnOrderType.OP_SELL
                        if pos.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
                            close_type = mt5manager.MTOrder.EnOrderType.OP_BUY

                        pos_volume = pos.Volume if pos.Volume else int(pos.VolumeExt / 10000)
                        close_volume = copy_close_volume_int(pos_volume, request.lots)
                        deal_fields = {
                            "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE),
                            "TypeFill": int(mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
                            "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
                            "Login": follower_login,
                            "Symbol": pos.Symbol,
                            "Type": int(close_type),
                            "Volume": close_volume,
                            "VolumeExt": close_volume * 10000,
                            "Position": pos.Position,
                            "PriceOrder": 0,
                            "Comment": target_comment,
                        }
                        send_result = api.dealer_send(deal_fields, wait_timeout=10.0, _timeout=15.0)
                        if send_result.status != "ok":
                            error_msg = (send_result.message if send_result.status == "sink_exception"
                                         else get_mt5_error_message(mt5_error()))
                            raise Exception(f"平仓失败 position={pos.Position}: {error_msg}")
                        if not first_order_id:
                            first_order_id = send_result.order_id

                    return pb.CopyTradeResponse.CopyResult(
                        follower_login=follower_login,
                        order_id=first_order_id,
                        success=True,
                        error="",
                    )

            try:
                return self._execute_with_retry(_do_close)
            except Exception as e:
                logger.error("CopyClose follower %s failed: %s", follower_login, e)
                return pb.CopyTradeResponse.CopyResult(
                    follower_login=follower_login,
                    order_id=0,
                    success=False,
                    error=str(e),
                )

        results = []
        success_count = 0
        failed_count = 0
        futures = {
            self.executor.submit(close_follower, login): login
            for login in request.follower_logins
        }
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.success:
                success_count += 1
                self._invalidate_user_cache(result.follower_login)
            else:
                failed_count += 1

        elapsed = time.time() - start_time
        logger.info("CopyClose completed: success=%d failed=%d elapsed=%.3fs",
                    success_count, failed_count, elapsed)

        return pb.CopyTradeResponse(
            ret_code=SUCCESS,
            ret_msg=f"跟随平仓完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=pb.CopyTradeResponse.Result(results=results),
        )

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
        logger.info("BatchSendOrders completed: success=%d failed=%d elapsed=%.3fs",
                    success_count, failed_count, elapsed)
        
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
        start_time = time.time()
        
        if not request.order_ids:
            return pb.BatchDeleteOrdersResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="order_ids 列表为空",
                time_now=get_current_timestamp(),
            )
        
        logger.info("BatchDeleteOrders: count=%d", len(request.order_ids))
        
        results = []
        success_count = 0
        failed_count = 0
        
        def delete_single_order(order_id: int):
            
            def _do_delete():
                conn_wrapper = None
                try:
                    conn_wrapper = self._pool.acquire(timeout=self.DEFAULT_TIMEOUT)
                    api = conn_wrapper.api

                    delete_ok = mt5_call_with_timeout(
                        lambda: api.OrderDelete(order_id),
                        timeout=10,
                        operation="OrderDelete"
                    )
                    if not delete_ok:
                        error_msg = get_mt5_error_message(mt5_error())
                        if error_msg == "Not found":
                            logger.warning("BatchDeleteOrders order_id=%s already gone (Not found), treating as success", order_id)
                        else:
                            raise Exception(f"OrderDelete failed: {error_msg}")
                    
                    return pb.BatchDeleteOrdersResponse.DeleteResult(
                        order_id=order_id,
                        success=True,
                        error="",
                    )
                    
                finally:
                    if conn_wrapper:
                        self._pool.release(conn_wrapper)
            
            try:
                return self._execute_with_retry(_do_delete)
            except Exception as e:
                logger.error("Delete order %s failed after retries: %s", 
                             order_id, e)
                return pb.BatchDeleteOrdersResponse.DeleteResult(
                    order_id=order_id,
                    success=False,
                    error=str(e),
                )
        
        futures = {
            self.executor.submit(delete_single_order, order_id): order_id
            for order_id in request.order_ids
        }
        
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.success:
                success_count += 1
            else:
                failed_count += 1
        
        elapsed = time.time() - start_time
        logger.info("BatchDeleteOrders completed: success=%d failed=%d elapsed=%.3fs",
                    success_count, failed_count, elapsed)
        
        if success_count > 0 and getattr(request, 'login', 0):
            self._invalidate_user_cache(request.login)
        
        result = pb.BatchDeleteOrdersResponse.Result(
            results=results,
        )
        
        return pb.BatchDeleteOrdersResponse(
            ret_code=SUCCESS if success_count else ERROR_GENERIC,
            ret_msg=f"批量删除完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )
