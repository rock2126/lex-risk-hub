"""MT5 异步交易服务

处理批量和异步交易操作:
- BatchClosePositions: 批量平仓（风控、强平）
- CopyTrade: 跟随开平仓（跟单交易）
- BatchSendOrders: 批量下单
- BatchDeleteOrders: 批量删除挂单

特点:
- 支持批量操作
- 异步并发处理
- 适用于风控强平、跟单等场景
"""
import logging
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC,
    get_current_timestamp, get_mt5_error_code, get_mt5_error_message,
    mt5_error, resolve_order_type, get_mt5_retcode_desc, lots_to_volume
)
from cache import RedisCache, CacheKeys
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError

logger = logging.getLogger(__name__)


def copy_comment(master_login: int, master_position: int) -> str:
    """跟单开仓写入的 comment，平仓时按此精确找回跟随仓（MT5 comment 上限 31 字符）"""
    return f"copy:{master_login}:{master_position}"


def copy_close_volume_int(position_volume_int: int, lots: float) -> int:
    """跟单平仓手数（MT5 Volume 整数单位）：lots>0 部分平仓（不超过持仓量），0=全平"""
    if lots <= 0:
        return position_volume_int
    volume_int = lots_to_volume(lots)
    return min(volume_int, position_volume_int) if volume_int >= 100 else 100


def copy_follower_volume_int(master_volume: float, multiplier: float, lots: float) -> int:
    """跟单手数（MT5 Volume 整数单位，0.01 lot = 100）：
    lots > 0 时为固定手数，否则按主仓手数 × 倍数；下限 0.01 lot。"""
    volume = lots if lots > 0 else master_volume * multiplier
    volume_int = lots_to_volume(volume)
    return volume_int if volume_int >= 100 else 100


class AsyncTradeService(BaseService, rpc.MT5ManagerServicer):
    """MT5 异步交易服务
    
    包含的方法:
    - BatchClosePositions: 批量平仓
    - CopyTrade: 跟随开平仓
    - BatchSendOrders: 批量下单
    - BatchDeleteOrders: 批量删除挂单
    """
    
    METHODS = [
        "BatchClosePositions",
        "CopyTrade",
        "CopyClose",
        "BatchSendOrders",
        "BatchDeleteOrders",
    ]
    
    # 超时和重试配置
    DEFAULT_TIMEOUT = 20.0  # 默认操作超时（秒）
    MAX_RETRIES = 2  # 最大重试次数
    RETRY_DELAY = 0.5  # 重试延迟（秒）

    def __init__(self, pool: MT5ConnectionPool, max_workers: int = None, cache: 'RedisCache | None' = None):
        super().__init__(pool)
        self._cache = cache
        
        # 动态设置 max_workers：不超过连接池大小的一半
        if max_workers is None:
            max_workers = min(10, max(2, self._pool.max_connections // 2))
        
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("AsyncTradeService initialized with %d methods, max_workers=%d (pool_size=%d), cache=%s", 
                    len(self.METHODS), max_workers, self._pool.max_connections, cache_status)
    
    def shutdown(self):
        """关闭服务"""
        logger.info("Shutting down AsyncTradeService executor...")
        self.executor.shutdown(wait=True)
        super().shutdown()
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
        error_code = ERROR_TIMEOUT  # MT5 API 调用超时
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
        """生成未知错误响应"""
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
        """失效用户相关缓存（交易后调用）"""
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
                # 清除 deals 和 orders_history 今日缓存，确保平仓后 GetDeals 能返回最新 deal
                import time as time_mod
                today_str = datetime.datetime.utcfromtimestamp(time_mod.time()).strftime("%Y%m%d")
                self._cache.delete(CacheKeys.deals_daily(login, today_str))
                self._cache.delete(CacheKeys.orders_history_daily(login, today_str))
                logger.debug("Invalidated cache for user %d (incl. deals/orders_history)", login)
            except Exception as e:
                logger.warning("Failed to invalidate user cache for %d: %s", login, e)
        # 清除 query_service 模块级内存缓存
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
        """带重试的操作执行
        
        Args:
            operation: 要执行的操作函数
            max_retries: 最大重试次数（默认使用 self.MAX_RETRIES）
            *args, **kwargs: 操作函数的参数
            
        Returns:
            操作结果
            
        Raises:
            最后一次失败的异常
        """
        if max_retries is None:
            max_retries = self.MAX_RETRIES
        
        # 不可重试的错误关键词 - 这些是确定性错误，重试没有意义
        non_retryable_errors = [
            "not found",
            "not exist", 
            "invalid",
            "already closed",
            "insufficient",
            "trade is disabled",      # MT5 Error 10017: 账户交易被禁用
            "10017",                   # MT5 Error 10017
            "market is closed",        # MT5 Error 10018: 市场关闭
            "10018",                   # MT5 Error 10018
            "not enough money",        # MT5 Error 10019: 资金不足
            "10019",                   # MT5 Error 10019
            "only long positions allowed",   # MT5 Error 10042
            "only short positions allowed",  # MT5 Error 10043
            "only position closing allowed", # MT5 Error 10044
        ]
        
        def is_retryable(error: Exception) -> bool:
            """判断错误是否可以重试"""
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
                # 检查是否是不可重试的错误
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
        """批量平仓
        
        用于风控强平、批量平仓等场景
        支持并发处理多个持仓
        
        优化策略:
        1. 先用 PositionRequestByTickets 一次性批量获取所有仓位信息
        2. 然后并发执行平仓操作，避免每个仓位重复查询
        """
        start_time = time.time()
        
        if not request.positions:
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="positions 列表为空",
                time_now=get_current_timestamp(),
            )
        
        position_ids = list(request.positions)
        logger.info("BatchClosePositions: user=%s count=%d positions=%s", 
                    request.login, len(position_ids), position_ids)
        
        # Step 1: 批量获取所有仓位信息（一次查询）
        positions_map: Dict[int, Any] = {}
        try:
            with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                api = conn_wrapper.api

                # 使用 PositionRequestByTickets 批量获取，比 N 次 PositionRequest 高效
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
            # 超时连接已在 get_connection 中被销毁，直接返回超时错误
            logger.error("BatchClosePositions: fetch positions timeout: %s", e)
            return self._timeout_error_response("BatchClosePositions", str(e))
        except Exception as e:
            logger.error("BatchClosePositions: failed to fetch positions: %s", e)
            return pb.BatchClosePositionsResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"获取仓位信息失败: {e}",
                time_now=get_current_timestamp(),
            )
        
        # Step 2: 并发执行平仓 - 使用预获取的仓位信息
        results = []
        success_count = 0
        failed_count = 0
        
        def close_single_position(position_id: int, position_info: Any):
            """平仓单个持仓 - 使用预获取的仓位信息"""
            # 保存持仓浮动盈亏作为 profit fallback
            position_profit = float(getattr(position_info, 'Profit', 0.0))
            
            def _do_close():
                # 使用 get_connection 上下文管理器：超时污染的连接会被销毁而非归还
                with self._pool.get_connection(timeout=self.DEFAULT_TIMEOUT) as conn_wrapper:
                    api = conn_wrapper.api

                    # 确定平仓方向（反向操作）
                    close_type = mt5manager.MTOrder.EnOrderType.OP_SELL
                    if position_info.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
                        close_type = mt5manager.MTOrder.EnOrderType.OP_BUY

                    # 平仓数量 (全部平仓)，同时设置 VolumeExt 避免 MT5 返回 10014 Invalid volume
                    close_volume = position_info.Volume if position_info.Volume else int(position_info.VolumeExt / 10000)
                    close_volume_ext = position_info.VolumeExt if position_info.VolumeExt else close_volume * 10000

                    # 创建平仓请求
                    # 注意: TA_STOPOUT_POSITION 是强平模式，需要特殊权限，可能返回 10013 Invalid request
                    # 目前使用 TA_DEALER_POS_EXECUTE（与 ClosePosition 一致）
                    # MTRequest(api) 构造函数需要绑定真实连接，DealerSend+DealerSink
                    # 的整段逻辑迁移到 worker 内的复合操作。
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

                    # 10036 = 持仓已被 SL/TP 平仓，用户意图已实现，视为成功
                    # 10039 = 已有平仓单在执行中，视为成功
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

                    # deal 记录通常还没写入 MT5 历史库，紧跟着平仓单去查必然查不到
                    # （实测样本 0/95 命中），直接用平仓前的持仓浮动盈亏，省掉这次注定失败的往返
                    profit = position_profit

                    return pb.BatchClosePositionsResponse.CloseResult(
                        position=position_id,
                        success=True,
                        error="",
                        profit=profit,
                    )
            
            try:
                return self._execute_with_retry(_do_close)
            except Exception as e:
                logger.warning("Close position %s failed: %s", position_id, e)
                return pb.BatchClosePositionsResponse.CloseResult(
                    position=position_id,
                    success=False,
                    error=str(e),
                    profit=0.0,
                )
        
        # 构建任务：只处理查询到的仓位，未找到的直接返回失败
        futures = {}
        for pos_id in position_ids:
            if pos_id in positions_map:
                future = self.executor.submit(
                    close_single_position, pos_id, positions_map[pos_id]
                )
                futures[future] = pos_id
            else:
                # 仓位未找到，直接记录失败
                results.append(pb.BatchClosePositionsResponse.CloseResult(
                    position=pos_id,
                    success=False,
                    error=f"Position {pos_id} not found",
                    profit=0.0,
                ))
                failed_count += 1
        
        # 收集并发执行结果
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
        
        # 失效用户缓存
        if success_count > 0 and request.login:
            self._invalidate_user_cache(request.login)
        
        result = pb.BatchClosePositionsResponse.Result(
            results=results,
        )
        
        return pb.BatchClosePositionsResponse(
            ret_code=SUCCESS,
            ret_msg=f"批量平仓完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def CopyTrade(self, request, context):
        """跟随开平仓（跟单交易）
        
        根据主账户的订单/持仓，在跟随账户上执行相同操作
        支持比例跟单（volume * ratio）
        
        注: 
        - master_position: 主账户的持仓 ticket，用于获取交易信息
        - direction: "same" 同向跟单, "reverse" 反向跟单
        - volume_multiplier: 交易量倍数 (0.5 = 50%, 2.0 = 200%)
        - lots: 固定跟单手数，>0 时优先于 volume_multiplier
        """
        start_time = time.time()
        
        if not request.follower_logins:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="follower_logins 列表为空",
                time_now=get_current_timestamp(),
            )
        
        # 1. 获取主账户的持仓信息（如果提供了 master_position）
        master_volume = 0.01  # 默认最小交易量
        master_type = mt5manager.MTOrder.EnOrderType.OP_BUY  # 默认买入
        master_symbol = request.symbol
        
        if request.master_position > 0:
            # 从主账户持仓获取信息 - 单独获取连接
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
                            master_volume = pos.VolumeExt / 100000000.0  # VolumeExt 精度
                            # 确定主账户方向
                            if pos.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
                                master_type = mt5manager.MTOrder.EnOrderType.OP_SELL
                            else:
                                master_type = mt5manager.MTOrder.EnOrderType.OP_BUY
                            break
            except MT5TimeoutError as e:
                # 超时说明 MT5 服务器不健康：连接已被销毁，中止本次跟单操作
                logger.error("CopyTrade: get master position timeout: %s", e)
                return self._timeout_error_response("CopyTrade", str(e))
            except Exception as e:
                logger.warning("Failed to get master position %s: %s", request.master_position, e)
        
        # 1.5 校验 symbol
        if not master_symbol:
            return pb.CopyTradeResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol 不能为空：请传入 symbol 字段，或确保 master_position 存在",
                time_now=get_current_timestamp(),
            )

        # 2. 计算跟随账户的交易方向
        if request.direction == "reverse":
            # 反向跟单
            if master_type == mt5manager.MTOrder.EnOrderType.OP_BUY:
                follower_type = mt5manager.MTOrder.EnOrderType.OP_SELL
            else:
                follower_type = mt5manager.MTOrder.EnOrderType.OP_BUY
        else:
            # 同向跟单
            follower_type = master_type
        
        # 3. 计算跟随账户的交易量
        lots = getattr(request, "lots", 0.0) or 0.0
        follower_volume_int = copy_follower_volume_int(master_volume, request.volume_multiplier, lots)

        logger.info("CopyTrade: master=%s position=%s followers=%d symbol=%s master_vol=%.2f multiplier=%.2f lots=%.2f follower_vol=%d direction=%s",
                    request.master_login, request.master_position, len(request.follower_logins),
                    master_symbol, master_volume, request.volume_multiplier, lots, follower_volume_int, request.direction)
        
        results = []
        success_count = 0
        failed_count = 0
        
        # 并发处理每个跟随账户 - 每个账户使用独立连接
        def execute_follower_trade(follower_login: int):
            """在跟随账户上执行交易 - 使用独立连接，带重试"""
            
            def _do_trade():
                conn_wrapper = None
                try:
                    # 从连接池获取独立连接（带超时）
                    conn_wrapper = self._pool.acquire(timeout=self.DEFAULT_TIMEOUT)
                    follower_api = conn_wrapper.api

                    # 创建交易请求 — MTRequest(api) 构造函数需要绑定真实连接，
                    # DealerSend+DealerSink 的整段逻辑迁移到 worker 内的复合操作。
                    deal_fields = {
                        "Login": follower_login,
                        "Symbol": master_symbol,
                        "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE),
                        "TypeFill": int(mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
                        "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
                        "Type": int(follower_type),
                        "Volume": follower_volume_int,
                        "PriceOrder": 0,  # 市价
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
                    # 释放连接回连接池
                    if conn_wrapper:
                        self._pool.release(conn_wrapper)
            
            # 带重试的执行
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
        
        # 使用线程池并发处理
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
        
        # 失效所有成功跟单的 follower 用户缓存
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
        """跟随平仓：带单者平仓后，按开仓时写入的 comment 找回各跟随账户的
        对应持仓并平掉。lots>0 为部分平仓手数，0=全平。"""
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
        """批量下单
        
        支持批量创建订单，并发处理，带超时重试
        """
        start_time = time.time()
        
        if not request.orders:
            return pb.BatchSendOrdersResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="orders 列表为空",
                time_now=get_current_timestamp(),
            )
        
        logger.info("BatchSendOrders: count=%d", len(request.orders))
        
        results = []
        success_count = 0
        failed_count = 0
        
        # 并发处理每个订单 - 每个订单获取独立连接
        def send_single_order(order_req):
            """发送单个订单 - 使用独立连接，带重试"""
            
            def _do_send():
                conn_wrapper = None
                try:
                    # 从连接池获取独立连接（带超时）
                    conn_wrapper = self._pool.acquire(timeout=self.DEFAULT_TIMEOUT)
                    api = conn_wrapper.api

                    # 创建订单请求 — MTRequest(api) 构造函数需要绑定真实连接，
                    # DealerSend+DealerSink 的整段逻辑迁移到 worker 内的复合操作。
                    deal_fields = {
                        "Login": order_req.login,
                        "Symbol": order_req.symbol,
                        "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE),
                        "TypeFill": int(mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
                        "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
                        "Volume": lots_to_volume(order_req.volume),  # 0.01 lot = 100
                    }

                    # 解析订单类型
                    try:
                        deal_fields["Type"] = int(resolve_order_type(order_req.type))
                    except ValueError:
                        deal_fields["Type"] = int(mt5manager.MTOrder.EnOrderType.OP_BUY)

                    if order_req.price > 0:
                        deal_fields["PriceOrder"] = order_req.price
                    if order_req.sl > 0:
                        deal_fields["PriceSL"] = order_req.sl
                    if order_req.tp > 0:
                        deal_fields["PriceTP"] = order_req.tp
                    if order_req.comment:
                        deal_fields["Comment"] = order_req.comment

                    send_result = api.dealer_send(deal_fields, wait_timeout=10.0, _timeout=15.0)

                    if send_result.status == "send_failed":
                        error_msg = get_mt5_error_message(mt5_error())
                        raise Exception(f"DealerSend failed: {error_msg}")

                    if send_result.status == "wait_timeout":
                        raise Exception("下单超时")

                    if send_result.status == "sink_exception":
                        raise Exception(send_result.message)

                    return pb.BatchSendOrdersResponse.OrderResult(
                        order_id=send_result.order_id,
                        success=True,
                        error="",
                    )
                    
                finally:
                    if conn_wrapper:
                        self._pool.release(conn_wrapper)
            
            # 带重试的执行
            try:
                return self._execute_with_retry(_do_send)
            except Exception as e:
                logger.error("Send order for user %s failed after retries: %s", 
                             order_req.login, e)
                return pb.BatchSendOrdersResponse.OrderResult(
                    order_id=0,
                    success=False,
                    error=str(e),
                )
        
        # 使用线程池并发处理
        futures = {
            self.executor.submit(send_single_order, order): order
            for order in request.orders
        }
        
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if result.success:
                success_count += 1
            else:
                failed_count += 1
        
        elapsed = time.time() - start_time
        logger.info("BatchSendOrders completed: success=%d failed=%d elapsed=%.3fs",
                    success_count, failed_count, elapsed)
        
        # 失效所有相关用户缓存
        if success_count > 0:
            invalidated_logins = set()
            for order in request.orders:
                if order.login and order.login not in invalidated_logins:
                    self._invalidate_user_cache(order.login)
                    invalidated_logins.add(order.login)
        
        result = pb.BatchSendOrdersResponse.Result(
            results=results,
        )
        
        return pb.BatchSendOrdersResponse(
            ret_code=SUCCESS,
            ret_msg=f"批量下单完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )
    
    def BatchDeleteOrders(self, request, context):
        """批量删除挂单
        
        并发处理，带超时重试
        """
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
        
        # 并发处理每个订单 - 每个订单获取独立连接
        def delete_single_order(order_id: int):
            """删除单个订单 - 使用独立连接，带重试"""
            
            def _do_delete():
                conn_wrapper = None
                try:
                    # 从连接池获取独立连接（带超时）
                    conn_wrapper = self._pool.acquire(timeout=self.DEFAULT_TIMEOUT)
                    api = conn_wrapper.api

                    delete_ok = mt5_call_with_timeout(
                        lambda: api.OrderDelete(order_id),
                        timeout=10,
                        operation="OrderDelete"
                    )
                    if not delete_ok:
                        error_msg = get_mt5_error_message(mt5_error())
                        # "Not found" 表示订单已不存在，视为撤单成功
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
            
            # 带重试的执行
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
        
        # 使用线程池并发处理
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
        
        # 失效用户缓存
        if success_count > 0 and getattr(request, 'login', 0):
            self._invalidate_user_cache(request.login)
        
        result = pb.BatchDeleteOrdersResponse.Result(
            results=results,
        )
        
        return pb.BatchDeleteOrdersResponse(
            ret_code=SUCCESS,
            ret_msg=f"批量删除完成: 成功{success_count}, 失败{failed_count}",
            time_now=get_current_timestamp(),
            result=result,
        )
