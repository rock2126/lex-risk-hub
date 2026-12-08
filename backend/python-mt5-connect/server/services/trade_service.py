"""MT5 交易服务

处理交易相关操作:
- SendOrder: 下单
- ClosePosition: 平仓
- DeleteOrder: 删除订单
- UpdateOrder: 修改订单
- RequestFirst / RequestLock: 请求锁定
- RequestConfirm: 确认请求
- RequestSend: 发送请求

特点:
- 与其他服务共享同一个 ManagerAPI 连接池（_manager_pool）
- 该连接池 pump_mode=0（连接池本身不需要 pump，只用于 API 调用）
- 高优先级处理
"""
import logging
import time
import threading
import uuid
from typing import Optional

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC, ERROR_NOT_FOUND,
    GOOD_RET_CODES,
    get_current_timestamp, get_mt5_error_code, get_mt5_error_message,
    mt5_error, resolve_order_type, get_mt5_retcode_desc, get_mt5_retcode_hint,
    build_mt_request, lots_to_volume
)

# MT5 EnOrderState：SDK 枚举缺失时（单测 mock）退化为协议规范值
try:
    _ORDER_STATE_FILLED = int(mt5manager.MTOrder.EnOrderState.ORDER_STATE_FILLED)      # 4
    _ORDER_STATES_GONE_OK = {
        int(mt5manager.MTOrder.EnOrderState.ORDER_STATE_CANCELED),                     # 2
        int(mt5manager.MTOrder.EnOrderState.ORDER_STATE_REJECTED),                     # 5
        int(mt5manager.MTOrder.EnOrderState.ORDER_STATE_EXPIRED),                      # 6
    }
except Exception:
    _ORDER_STATE_FILLED = 4
    _ORDER_STATES_GONE_OK = {2, 5, 6}
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from cache import RedisCache, CacheKeys

logger = logging.getLogger(__name__)


class DealerSink:
    """MT5 Dealer 异步回调处理器
    
    回调顺序：
    1. OnDealerAnswer - 收到订单号（先触发）
    2. OnDealerResult - 收到执行结果（后触发）
    """
    INTERNAL_TIMEOUT = 60
    
    def __init__(self):
        self.orderId = 0
        self.order = 0
        self.deal_id = 0
        self.retcode = 0
        self.price = 0.0
        self.event = threading.Event()
        self._internal = threading.Event()
        self.exception = None
        self._start_time = time.time()

    def OnDealerResult(self, result: mt5manager.MTConfirm):
        elapsed = time.time() - self._start_time
        logger.info("Dealer result: retcode=%s success=%s deal_id=%s elapsed=%.3fs", 
                    result.Retcode, result.Retcode in GOOD_RET_CODES, 
                    getattr(result, "DealID", 0), elapsed)
        self.retcode = result.Retcode
        self.price = getattr(result, "Price", 0.0)
        self.deal_id = getattr(result, "DealID", 0)
        if result.Retcode in GOOD_RET_CODES:
            self._internal.set()
            return
        desc = get_mt5_retcode_desc(result.Retcode)
        self.exception = Exception(f"MT5 Error {result.Retcode}: {desc}")
        self._internal.set()

    def OnDealerAnswer(self, request: mt5manager.MTRequest):
        self.orderId = request.Order
        self.order = request.Order
        elapsed = time.time() - self._start_time
        logger.info("Dealer answer position=%s order=%s elapsed=%.3fs", 
                    request.Position, request.Order, elapsed)
        if not self._internal.wait(timeout=self.INTERNAL_TIMEOUT):
            logger.error("DealerSink internal timeout waiting for OnDealerResult")
            self.exception = Exception("Internal timeout waiting for dealer result")
        self.event.set()

    def wait(self, timeout=20):
        result = self.event.wait(timeout=timeout)
        if not result:
            elapsed = time.time() - self._start_time
            logger.warning("DealerSink wait timeout after %.3fs", elapsed)
        return result


class TradeService(BaseService, rpc.MT5ManagerServicer):
    """MT5 交易服务

    包含的方法:
    - SendOrder: 下单（市价单/挂单）
    - ClosePosition: 平仓
    - DeleteOrder: 删除挂单
    - UpdateOrder: 修改挂单
    - RequestFirst / RequestLock: 请求锁定
    - RequestConfirm: 确认交易请求
    - RequestSend: 发送交易请求
    """
    
    # 服务包含的方法列表 (根据 SERVICE_SPLIT_ARCHITECTURE.md 文档)
    METHODS = [
        # 基础交易
        "SendOrder",
        "ClosePosition",
        "DeleteOrder",
        "UpdateOrder",
        # Dealer 请求
        "RequestFirst",
        "RequestLock",
        "RequestConfirm",
        "RequestSend",
    ]
    
    def __init__(self, pool: MT5ConnectionPool, cache: Optional[RedisCache] = None):
        super().__init__(pool)
        self._cache = cache
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("TradeService initialized with %d methods, cache=%s", len(self.METHODS), cache_status)

    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
        response_map = {
            "SendOrder": lambda: pb.SendOrderResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.SendOrderResponse.Result(),
            ),
            "ClosePosition": lambda: pb.ClosePositionResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.ClosePositionResponse.Result(),
            ),
            "DeleteOrder": lambda: pb.DeleteOrderResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(),
            ),
            "UpdateOrder": lambda: pb.UpdateOrderResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(),
            ),
            "RequestFirst": lambda: pb.RequestFirstResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.MTRequest(),
            ),
            "RequestLock": lambda: pb.RequestLockResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.MTRequest(),
            ),
            "RequestConfirm": lambda: pb.RequestConfirmResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(),
            ),
            "RequestSend": lambda: pb.RequestSendResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.DealerResponse(),
            ),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    def _unknown_error_response(self, method_name: str, error_msg: str):
        """生成未知错误响应"""
        response_map = {
            "SendOrder": lambda: pb.SendOrderResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.SendOrderResponse.Result(),
            ),
            "ClosePosition": lambda: pb.ClosePositionResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.ClosePositionResponse.Result(),
            ),
            "DeleteOrder": lambda: pb.DeleteOrderResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            ),
            "UpdateOrder": lambda: pb.UpdateOrderResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            ),
            "RequestFirst": lambda: pb.RequestFirstResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.MTRequest(),
            ),
            "RequestLock": lambda: pb.RequestLockResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.MTRequest(),
            ),
            "RequestConfirm": lambda: pb.RequestConfirmResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(),
            ),
            "RequestSend": lambda: pb.RequestSendResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.DealerResponse(),
            ),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    # ========== 辅助方法 ==========
    
    def _invalidate_user_cache(self, login: int):
        """失效用户相关缓存（交易后调用）
        
        清除：user, account, orders(Opened), orders(PendingOnly), positions, deals(today), orders_history(today)
        确保下单/平仓/改单/撤单后立即查询能拿到最新数据。
        """
        import datetime
        if self._cache and self._cache.enabled:
            try:
                # 清除 deals 和 orders_history 今日缓存，确保平仓后 GetDeals 能返回最新 deal
                today_str = datetime.datetime.utcfromtimestamp(time.time()).strftime("%Y%m%d")
                # 原来是 7 次独立 delete (7 次 Redis 往返)，合并成 1 次 DEL 多 key
                # —— 这段在返回响应前同步执行，直接计入每笔下单/平仓的响应延迟
                self._cache.delete_many([
                    CacheKeys.user(login),
                    CacheKeys.account(login),
                    CacheKeys.orders(login, "Opened"),
                    CacheKeys.orders(login, "PendingOnly"),
                    CacheKeys.positions(login),
                    CacheKeys.deals_daily(login, today_str),
                    CacheKeys.orders_history_daily(login, today_str),
                ])
                logger.debug("Invalidated cache for user %d (user/account/orders/positions/deals/orders_history)", login)
            except Exception as e:
                logger.warning("Failed to invalidate user cache for %d: %s", login, e)
    
    # ========== 基础交易方法 ==========
    
    @with_pool_connection
    def SendOrder(self, request, context):
        """下单（市价单/挂单）"""
        
        logger.info("SendOrder request login=%s symbol=%s volume=%s type=%s expiration=%s",
                    request.login, request.symbol, request.volume, request.type, 
                    getattr(request, 'expiration', ''))
        
        if not request.login or not request.symbol or request.volume <= 0:
            return pb.SendOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login/Symbol/Volume 参数无效",
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        api = self.api

        # 根据订单类型设置不同的 Action 和 TypeFill
        order_type_lower = (request.type or "").strip().lower()
        if order_type_lower in ("buy", "sell"):
            action = mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE
            type_fill = mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK
        else:
            action = mt5manager.MTRequest.EnTradeActions.TA_DEALER_ORD_PENDING
            type_fill = mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_RETURN

        # 处理过期时间
        expiration_ts = 0
        if hasattr(request, 'expiration') and request.expiration:
            try:
                from datetime import datetime
                # 支持 ISO 8601 格式: 2026-02-06T00:09:00Z 或 2026-02-06T00:09:00
                exp_str = request.expiration.replace('Z', '+00:00')
                if '+' in exp_str or exp_str.endswith('Z'):
                    dt = datetime.fromisoformat(exp_str)
                else:
                    dt = datetime.fromisoformat(exp_str)
                expiration_ts = int(dt.timestamp())
                logger.debug("SendOrder parsed expiration: %s -> %d", request.expiration, expiration_ts)
            except Exception as e:
                logger.warning("SendOrder failed to parse expiration '%s': %s", request.expiration, e)

        order_fields = {
            "Action": int(action),
            "TypeFill": int(type_fill),
            "Login": request.login,
            "Symbol": request.symbol,
            "Volume": lots_to_volume(request.volume),
            "PriceOrder": request.price,
            "PriceSL": request.sl,
            "PriceTP": request.tp,
        }
        # 设置 TypeTime 和 TimeExpiration
        if expiration_ts > 0:
            order_fields["TypeTime"] = int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_SPECIFIED)
            order_fields["TimeExpiration"] = expiration_ts
            logger.debug("SendOrder set TypeTime=SPECIFIED, TimeExpiration=%d", expiration_ts)
        else:
            order_fields["TypeTime"] = int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC)

        try:
            order_fields["Type"] = int(resolve_order_type(request.type))
        except ValueError as err:
            return pb.SendOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=str(err),
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        if request.comment:
            order_fields["Comment"] = request.comment

        # DealerSend + DealerSink 的整段逻辑迁移到 worker 内的复合操作
        # （MTRequest(api) 构造函数需要绑定真实连接，不能跨进程传对象）。
        # _timeout 要覆盖 worker 内 sink.wait(20s) 的等待时间，留出余量。
        result = api.dealer_send(order_fields, wait_timeout=10.0, _timeout=15.0)

        if result.status == "send_failed":
            error = mt5_error()
            logger.error("SendOrder DealerSend failed login=%s symbol=%s volume=%s type=%s err=%s desc=%s",
                        request.login, request.symbol, request.volume, request.type, error, get_mt5_error_message(error))
            return pb.SendOrderResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"发送失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        if result.status == "wait_timeout":
            logger.error("SendOrder timeout login=%s symbol=%s volume=%s type=%s",
                        request.login, request.symbol, request.volume, request.type)
            return pb.SendOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="下单超时，请稍后重试",
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        if result.status == "sink_exception":
            retcode = result.retcode if result.retcode else ERROR_GENERIC
            hint = get_mt5_retcode_hint(retcode)
            ret_msg = (f"下单被拒: {result.message} "
                       f"[login={request.login} symbol={request.symbol} "
                       f"volume={request.volume} type={request.type}]")
            if hint:
                ret_msg += f" 提示: {hint}"
            logger.error("SendOrder dealer sink exception login=%s symbol=%s volume=%s type=%s retcode=%s err=%s hint=%s",
                        request.login, request.symbol, request.volume, request.type, retcode, result.message, hint)
            return pb.SendOrderResponse(
                ret_code=retcode,
                ret_msg=ret_msg,
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        logger.info("SendOrder success login=%s order=%s", request.login, result.order_id)
        self._invalidate_user_cache(request.login)
        return pb.SendOrderResponse(
            ret_code=SUCCESS,
            ret_msg="send order success",
            time_now=get_current_timestamp(),
            result=pb.SendOrderResponse.Result(order_id=result.order_id),
        )
    
    @with_pool_connection
    def ClosePosition(self, request, context):
        """平仓指定持仓"""
        trace_id = uuid.uuid4().hex[:8]
        step = 0

        def _log(level, msg, *args):
            nonlocal step
            step += 1
            prefix = f"[平仓追踪={trace_id}][步骤{step:02d}] "
            getattr(logger, level)(prefix + msg, *args)

        _log("info", "收到平仓请求: login=%s position=%s volume=%s",
             request.login, request.position, request.volume)

        if not request.login or request.login <= 0:
            _log("warning", "参数校验失败: login 无效, login=%s", request.login)
            return pb.ClosePositionResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login ID 必须提供",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )
        if not request.position or request.position <= 0:
            _log("warning", "参数校验失败: position 无效, position=%s", request.position)
            return pb.ClosePositionResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Position ticket 必须提供",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )

        api = self.api
        _log("debug", "参数校验通过, 准备查询持仓")

        # 获取目标持仓 — 按 ticket 精确查询，避免遍历全部持仓
        try:
            positions = mt5_call_with_timeout(
                lambda: api.PositionRequestByTickets([request.position]),
                timeout=30,
                operation="PositionRequestByTickets",
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            _log("error", "查询持仓超时: login=%s position=%s 错误=%s",
                 request.login, request.position, e)
            return pb.ClosePositionResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )
        _log("debug", "持仓查询完成: 返回数量=%s", len(positions) if positions else 0)

        target_position = None
        for pos in (positions or []):
            if pos.Position == request.position:
                target_position = pos
                break

        if not target_position:
            _log("warning", "目标持仓不存在: position=%s", request.position)
            return pb.ClosePositionResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg=f"持仓 {request.position} 不存在",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )

        _log("debug", "找到目标持仓: symbol=%s action=%s volume_ext=%s profit=%s swap=%s",
             target_position.Symbol, target_position.Action, target_position.VolumeExt,
             getattr(target_position, 'Profit', 0.0), getattr(target_position, 'Storage', 0.0))

        # 保存持仓当前浮动盈亏，作为平仓 profit 的 fallback
        # （deal 可能不会立即写入历史数据库，DealRequest 查不到）
        position_profit = float(getattr(target_position, 'Profit', 0.0))

        # 确定平仓方向（反向操作）
        close_type = mt5manager.MTOrder.EnOrderType.OP_SELL
        if target_position.Action == mt5manager.MTPosition.EnPositionAction.POSITION_SELL:
            close_type = mt5manager.MTOrder.EnOrderType.OP_BUY

        # 平仓数量
        # MT5 平仓需同时设置 Volume (10000 scale) 和 VolumeExt (100M scale)
        # 否则 MT5 Server 在验证 Position 时会因 VolumeExt=0 返回 10014 Invalid volume
        if request.volume > 0:
            # round 而非截断：float 手数（如 0.29）×10000 可能落在 2899.999…，截断会差一个步长
            close_volume = lots_to_volume(request.volume)
            close_volume_ext = lots_to_volume(request.volume, 100000000)
        else:
            # 全部平仓：直接使用持仓的原始 Volume/VolumeExt 字段，避免整除精度损失
            close_volume = target_position.Volume if target_position.Volume else int(target_position.VolumeExt / 10000)
            close_volume_ext = target_position.VolumeExt if target_position.VolumeExt else close_volume * 10000

        close_lots = close_volume / 10000.0
        position_lots = (target_position.VolumeExt / 100000000.0) if target_position.VolumeExt \
            else (target_position.Volume or 0) / 10000.0

        _log("debug", "平仓参数确定: 方向=%s 数量=%s 数量ext=%s 平仓手数=%s 持仓手数=%s",
             close_type, close_volume, close_volume_ext, close_lots, position_lots)

        # 创建平仓请求 — MTRequest(api) 构造函数需要绑定真实连接，不能跨进程
        # 传对象，整段"构建+DealerSend+等待回调"迁移到 worker 内的复合操作。
        order_fields = {
            "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE),
            "TypeFill": int(mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK),
            "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
            "Login": request.login,
            "Symbol": target_position.Symbol,
            "Type": int(close_type),
            "Volume": close_volume,
            "VolumeExt": close_volume_ext,
            "PriceOrder": 0,
            "Position": request.position,
            "Comment": f"Close position {request.position}",
        }

        _log("debug", "订单参数已构建, 准备发送: login=%s symbol=%s type=%s volume=%s",
             order_fields["Login"], order_fields["Symbol"], order_fields["Type"], order_fields["Volume"])

        # 发送订单
        result = api.dealer_send(order_fields, wait_timeout=10.0, _timeout=15.0)

        if result.status == "send_failed":
            error = mt5_error()
            _log("error", "DealerSend 失败: login=%s position=%s 平仓手数=%s 错误=%s",
                 request.login, request.position, close_lots, error)
            return pb.ClosePositionResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"平仓失败: {get_mt5_error_message(error) if error else 'DealerSend failed'}",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )

        _log("debug", "DealerSend 成功, 等待回调结果 (超时20s)")

        if result.status == "wait_timeout":
            _log("error", "等待 Dealer 回调超时: login=%s position=%s 平仓手数=%s",
                 request.login, request.position, close_lots)
            return pb.ClosePositionResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="平仓超时",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )

        if result.status == "sink_exception":
            retcode = result.retcode if result.retcode else ERROR_GENERIC
            hint = get_mt5_retcode_hint(retcode)
            ret_msg = (f"平仓被拒: {result.message} [login={request.login} position={request.position} "
                       f"平仓手数={close_lots:g} 持仓手数={position_lots:g}]")
            if hint:
                ret_msg += f" 提示: {hint}"
            _log("error", "ClosePosition dealer sink exception login=%s position=%s 平仓手数=%s 持仓手数=%s "
                 "volume=%s volume_ext=%s retcode=%s err=%s hint=%s",
                 request.login, request.position, close_lots, position_lots,
                 close_volume, close_volume_ext, retcode, result.message, hint)
            return pb.ClosePositionResponse(
                ret_code=retcode,
                ret_msg=ret_msg,
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )

        _log("debug", "收到 Dealer 回调: retcode=%s order_id=%s deal_id=%s",
             result.retcode, result.order_id, result.deal_id)

        # 10036 = Position already closed (SL/TP triggered) — 用户意图已实现，视为成功
        # 10039 = Close order already exists — 已有平仓单在执行中，视为成功
        if result.retcode in (10036, 10039):
            _log("info", "ClosePosition retcode=%s (position closing/closed), treating as success: position=%s",
                 result.retcode, request.position)
            self._invalidate_user_cache(request.login)
            return pb.ClosePositionResponse(
                ret_code=SUCCESS,
                ret_msg="持仓正在平仓中" if result.retcode == 10039 else "持仓已被止损/止盈平仓",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(
                    order_id=0,
                    close_price=0,
                    close_time=get_current_timestamp(),
                    profit=position_profit,
                )
            )

        if result.retcode not in GOOD_RET_CODES:
            _log("error",
                 "平仓失败: retcode=%s login=%s position=%s symbol=%s "
                 "order_type=%s volume=%s 平仓手数=%s 持仓手数=%s order_id=%s deal_id=%s price=%s",
                 result.retcode, request.login, request.position,
                 target_position.Symbol, order_fields["Type"], order_fields["Volume"],
                 close_lots, position_lots,
                 result.order_id, result.deal_id, result.price)
            return pb.ClosePositionResponse(
                ret_code=result.retcode,
                ret_msg=f"平仓失败: retcode={result.retcode} 平仓手数={close_lots:g} 持仓手数={position_lots:g}",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result()
            )

        # deal 记录通常还没写入 MT5 历史库，紧跟着平仓单去查必然查不到
        # （实测样本 0/95 命中），直接用平仓前的持仓浮动盈亏，省掉这次注定失败的往返
        profit = position_profit

        _log("info", "平仓完成: login=%s position=%s order=%s profit=%s",
             request.login, request.position, result.order_id, profit)
        self._invalidate_user_cache(request.login)
        return pb.ClosePositionResponse(
            ret_code=SUCCESS,
            ret_msg="平仓成功",
            time_now=get_current_timestamp(),
            result=pb.ClosePositionResponse.Result(
                order_id=result.order_id,
                close_price=result.price,
                close_time=get_current_timestamp(),
                profit=profit,
            )
        )
    
    @with_pool_connection
    def DeleteOrder(self, request, context):
        """删除挂单"""
        
        logger.info("DeleteOrder request order_id=%s login=%s", request.order_id, getattr(request, 'login', 0))
        
        if not request.order_id or request.order_id <= 0:
            return pb.DeleteOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Order ID 必须提供",
                time_now=get_current_timestamp()
            )
        
        api = self.api

        # 使用请求中的 login (用于缓存失效)
        login = getattr(request, 'login', 0) or 0

        try:
            delete_ok = mt5_call_with_timeout(
                lambda: api.OrderDelete(request.order_id),
                timeout=10,
                operation="OrderDelete"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("DeleteOrder timeout order_id=%s: %s", request.order_id, e)
            return pb.DeleteOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp()
            )

        if not delete_ok:
            error = mt5_error()
            error_msg = error[2] if error and len(error) > 2 else "OrderDelete failed"
            # "Not found" 只说明订单不在挂单表，用历史表消歧且 fail-closed：
            # 仅历史证明已撤销/拒绝/过期才视为幂等成功；已成交（持仓已生成）
            # 或查不到（HistoryRequestByTickets 有回溯窗口）一律报错。
            if error_msg == "Not found":
                hist_state = None
                try:
                    hist = mt5_call_with_timeout(
                        lambda: api.HistoryRequestByTickets([request.order_id]),
                        timeout=10,
                        operation="HistoryRequestByTickets"
                    )
                    if isinstance(hist, (list, tuple)) and hist:
                        hist_state = int(getattr(hist[0], 'State', -1))
                except MT5TimeoutError as e:
                    self._mark_conn_poisoned(e.operation)
                    logger.warning("DeleteOrder order_id=%s history disambiguation timeout: %s",
                                   request.order_id, e)
                except Exception as e:
                    logger.warning("DeleteOrder order_id=%s history disambiguation failed: %s",
                                   request.order_id, e)

                if hist_state in _ORDER_STATES_GONE_OK:
                    logger.warning("DeleteOrder order_id=%s already canceled/expired (state=%s), idempotent success",
                                   request.order_id, hist_state)
                    # 落到统一的成功返回
                elif hist_state == _ORDER_STATE_FILLED:
                    logger.warning("DeleteOrder order_id=%s is FILLED (position exists), rejecting",
                                   request.order_id)
                    return pb.DeleteOrderResponse(
                        ret_code=ERROR_INVALID_PARAM,
                        ret_msg="订单已成交，无法撤单（持仓已生成，请用 ClosePosition 平仓）",
                        time_now=get_current_timestamp()
                    )
                else:
                    logger.warning("DeleteOrder order_id=%s not in open/history (hist_state=%s), rejecting",
                                   request.order_id, hist_state)
                    return pb.DeleteOrderResponse(
                        ret_code=ERROR_NOT_FOUND,
                        ret_msg="订单不存在或不在可撤销状态",
                        time_now=get_current_timestamp()
                    )
            else:
                logger.error("DeleteOrder failed order_id=%s err=%s desc=%s", request.order_id, error, get_mt5_error_message(error))
                return pb.DeleteOrderResponse(
                    ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                    ret_msg=get_mt5_error_message(error) if error else error_msg,
                    time_now=get_current_timestamp()
                )
        
        logger.info("DeleteOrder success order_id=%s login=%s", request.order_id, login)
        # 失效用户缓存，确保撤单后立即查询拿到最新数据
        if login:
            self._invalidate_user_cache(login)
        return pb.DeleteOrderResponse(
            ret_code=SUCCESS,
            ret_msg="删除成功",
            time_now=get_current_timestamp()
        )
    
    @with_pool_connection
    def RequestConfirm(self, request, context):
        """确认交易请求"""
        
        logger.info("RequestConfirm request id=%s", request.id)
        
        if not request.id or request.id <= 0:
            return pb.RequestConfirmResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Request ID 必须提供",
                time_now=get_current_timestamp()
            )
        
        api = self.api
        req_confirm = request.confirm
        confirm_fields = {
            "ID": request.id,
            "Retcode": req_confirm.retcode if req_confirm.retcode else 10009,  # TRADE_RETCODE_DONE
            "Volume": lots_to_volume(req_confirm.volume) if req_confirm.volume else 0,
            "Price": req_confirm.price if req_confirm.price else 0,
        }

        # MTConfirm(api) 构造函数需要绑定真实连接，不能跨进程传对象，迁移到
        # worker 内的复合操作。
        if not api.dealer_answer(confirm_fields):
            error = mt5_error()
            logger.error("RequestConfirm failed id=%s err=%s desc=%s", request.id, error, get_mt5_error_message(error))
            return pb.RequestConfirmResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"确认失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp()
            )
        
        logger.info("RequestConfirm success id=%s", request.id)
        return pb.RequestConfirmResponse(
            ret_code=SUCCESS,
            ret_msg="确认成功",
            time_now=get_current_timestamp()
        )
    
    @with_pool_connection
    def RequestSend(self, request, context):
        """发送交易请求"""
        
        logger.info("RequestSend request")
        
        if not request.request:
            return pb.RequestSendResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Request 必须提供",
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )
        
        # 验证必须字段
        if not request.request.login:
            return pb.RequestSendResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须提供",
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )
        if not request.request.symbol:
            return pb.RequestSendResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Symbol 必须提供",
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )
        if request.request.volume <= 0:
            return pb.RequestSendResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Volume 必须大于 0",
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )
        
        api = self.api

        # 根据订单类型设置 Action 和 TypeFill
        order_type_lower = (request.request.type or "").strip().lower()
        if order_type_lower in ("buy", "sell"):
            action = mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_EXECUTE
            type_fill = mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_FOK
        else:
            action = mt5manager.MTRequest.EnTradeActions.TA_DEALER_ORD_PENDING
            type_fill = mt5manager.MTOrder.EnOrderFilling.ORDER_FILL_RETURN

        dealer_fields = {
            "Login": request.request.login,
            "Symbol": request.request.symbol,
            "Action": int(action),
            "TypeFill": int(type_fill),
            "TypeTime": int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC),
            # Volume 需要乘以 10000 (0.01 lot = 100)
            "Volume": lots_to_volume(request.request.volume),
            "PriceOrder": float(request.request.price) if request.request.price else 0.0,
            "PriceSL": float(request.request.sl) if request.request.sl else 0.0,
            "PriceTP": float(request.request.tp) if request.request.tp else 0.0,
            "Comment": request.request.comment or "",
            "TimeExpiration": request.request.time_expiration or 0,
        }

        try:
            dealer_fields["Type"] = int(resolve_order_type(request.request.type))
        except ValueError as err:
            return pb.RequestSendResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=str(err),
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )

        # MTRequest(api) 构造函数需要绑定真实连接，DealerSend+DealerSink 的
        # 整段逻辑迁移到 worker 内的复合操作。
        result = api.dealer_send(dealer_fields, wait_timeout=10.0, _timeout=15.0)

        if result.status == "send_failed":
            error = mt5_error()
            logger.error("RequestSend DealerSend failed login=%s symbol=%s volume=%s type=%s err=%s desc=%s",
                        request.request.login, request.request.symbol, request.request.volume, request.request.type, error, get_mt5_error_message(error))
            return pb.RequestSendResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"发送失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )

        if result.status == "wait_timeout":
            logger.error("RequestSend timeout login=%s symbol=%s volume=%s type=%s",
                        request.request.login, request.request.symbol, request.request.volume, request.request.type)
            return pb.RequestSendResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="请求超时，请稍后重试",
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )

        if result.status == "sink_exception":
            retcode = getattr(result, "retcode", None)
            hint = get_mt5_retcode_hint(retcode)
            ret_msg = (f"交易请求被拒: {result.message} "
                       f"[login={request.request.login} symbol={request.request.symbol} "
                       f"volume={request.request.volume} type={request.request.type}]")
            if hint:
                ret_msg += f" 提示: {hint}"
            logger.error("RequestSend dealer sink exception login=%s symbol=%s volume=%s type=%s retcode=%s err=%s hint=%s",
                        request.request.login, request.request.symbol, request.request.volume,
                        request.request.type, retcode, result.message, hint)
            return pb.RequestSendResponse(
                ret_code=int(retcode) if retcode else ERROR_GENERIC,
                ret_msg=ret_msg,
                time_now=get_current_timestamp(),
                result=pb.DealerResponse()
            )

        logger.info("RequestSend success order=%s", result.order_id)
        self._invalidate_user_cache(request.request.login)
        return pb.RequestSendResponse(
            ret_code=SUCCESS,
            ret_msg="发送成功",
            time_now=get_current_timestamp(),
            result=pb.DealerResponse(order=result.order_id)
        )

    # ========== 订单管理方法 ==========
    
    @with_pool_connection
    def UpdateOrder(self, request, context):
        """更新订单（限价单修改价格/止损/止盈）"""
        logger.info("UpdateOrder request order_id=%s", request.order_id)
        
        if not request.order_id or request.order_id <= 0:
            return pb.UpdateOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Order ID 必须提供",
                time_now=get_current_timestamp()
            )
        
        api = self.api
        
        try:
            order = mt5_call_with_timeout(
                lambda: api.OrderRequest(request.order_id),
                timeout=10,
                operation="OrderRequest"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("UpdateOrder OrderRequest timeout: %s", e)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp()
            )
        
        if not order:
            login = request.order.login if request.order else 0
            if login > 0:
                logger.info("UpdateOrder order not found, trying as position. order_id=%s login=%s",
                           request.order_id, login)
                return self._modify_position_sltp(api, request)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="订单不存在",
                time_now=get_current_timestamp()
            )
        
        order_state = order.State if hasattr(order, 'State') else 0
        if order_state == 4:  # ORDER_STATE_FILLED
            login = request.order.login if request.order else 0
            if login > 0:
                logger.info("UpdateOrder order is FILLED, modifying position instead. order_id=%s", request.order_id)
                return self._modify_position_sltp(api, request)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="订单已成交，修改止损止盈需要提供 login",
                time_now=get_current_timestamp()
            )
        
        # OrderRequest(取)→改字段→OrderUpdate(提交) 迁移到 worker 内的
        # order_update 复合操作（同 UpdateUser 的原因：取到的 MTOrder 绑定着
        # worker 进程里的连接，不能跨进程传递去改字段再提交），这里只构建
        # changes dict，不再直接修改 order。
        changes = {}
        if request.order:
            if request.order.price_order > 0:
                changes["PriceOrder"] = request.order.price_order
            if request.order.HasField("price_sl") and request.order.price_sl >= 0:
                changes["PriceSL"] = request.order.price_sl
            if request.order.HasField("price_tp") and request.order.price_tp >= 0:
                changes["PriceTP"] = request.order.price_tp
            # UpdateOrder 无法区分 proto 默认值 0 和“显式清空”，
            # 因此这里以 type_time 作为 expiration 变更意图的主信号。
            type_time = (request.order.type_time or "").strip().upper()
            if type_time in ("GTC", "ORDER_TIME_GTC"):
                # 显式切回 GTC 时，必须同时清空 TimeExpiration。
                changes["TimeExpiration"] = 0
                changes["TypeTime"] = int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_GTC)
                logger.info("UpdateOrder set TypeTime=GTC, TimeExpiration=0")
            elif type_time in ("SPECIFIED", "ORDER_TIME_SPECIFIED"):
                # 显式指定到期时间时，要求上游传入有效时间戳，避免保留脏值。
                if request.order.time_expiration <= 0:
                    return pb.UpdateOrderResponse(
                        ret_code=ERROR_INVALID_PARAM,
                        ret_msg="type_time=SPECIFIED 时必须提供有效的 time_expiration",
                        time_now=get_current_timestamp()
                    )
                changes["TimeExpiration"] = request.order.time_expiration
                changes["TypeTime"] = int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_SPECIFIED)
                logger.info("UpdateOrder set TypeTime=SPECIFIED, TimeExpiration=%d", request.order.time_expiration)
            elif request.order.time_expiration > 0:
                # 兼容历史调用：未传 type_time，但明确给了 expiration 时仍按 SPECIFIED 处理。
                changes["TimeExpiration"] = request.order.time_expiration
                changes["TypeTime"] = int(mt5manager.MTOrder.EnOrderTime.ORDER_TIME_SPECIFIED)
                logger.info("UpdateOrder set TypeTime=SPECIFIED, TimeExpiration=%d", request.order.time_expiration)
            if request.order.comment:
                changes["Comment"] = request.order.comment

        try:
            update_result = mt5_call_with_timeout(
                lambda: api.order_update(request.order_id, changes),
                timeout=10,
                operation="OrderUpdate"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("UpdateOrder timeout order_id=%s: %s", request.order_id, e)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp()
            )

        if update_result is None or not update_result.ok:
            error = mt5_error()
            logger.error("UpdateOrder failed order_id=%s err=%s desc=%s", request.order_id, error, get_mt5_error_message(error))
            return pb.UpdateOrderResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"更新失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp()
            )
        
        logger.info("UpdateOrder success order_id=%s", request.order_id)
        # 更新挂单后失效缓存
        if request.order and request.order.login > 0:
            self._invalidate_user_cache(request.order.login)
        return pb.UpdateOrderResponse(
            ret_code=SUCCESS,
            ret_msg="更新成功",
            time_now=get_current_timestamp()
        )
    
    def _modify_position_sltp(self, api, request):
        """修改持仓的止损止盈"""
        login = request.order.login
        position_id = request.order_id
        
        try:
            positions = mt5_call_with_timeout(
                lambda: api.PositionRequestByTickets([position_id]),
                timeout=30,
                operation="PositionRequestByTickets",
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("ModifyPosition PositionRequestByTickets timeout login=%s position=%s: %s", login, position_id, e)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp()
            )
        
        target_pos = None
        for pos in (positions or []):
            if pos.Position == position_id:
                target_pos = pos
                break
        
        if not target_pos:
            logger.error("ModifyPosition position not found login=%s position_id=%s", login, position_id)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=f"持仓 {position_id} 不存在",
                time_now=get_current_timestamp()
            )
        
        dealer_fields = {
            "Action": int(mt5manager.MTRequest.EnTradeActions.TA_DEALER_POS_MODIFY),
            "Login": login,
            "Symbol": target_pos.Symbol,
            "Position": position_id,
            "Type": int(target_pos.Action),
            "Volume": int(target_pos.VolumeExt / 10000) if target_pos.VolumeExt > 0 else target_pos.Volume,
            "PriceOrder": target_pos.PriceOpen,
            "PriceSL": (request.order.price_sl
                        if request.order.HasField("price_sl") and request.order.price_sl >= 0
                        else target_pos.PriceSL),
            "PriceTP": (request.order.price_tp
                        if request.order.HasField("price_tp") and request.order.price_tp >= 0
                        else target_pos.PriceTP),
        }

        logger.info("ModifyPosition sending TA_DEALER_POS_MODIFY login=%s position=%s SL=%s TP=%s",
                   login, position_id, dealer_fields["PriceSL"], dealer_fields["PriceTP"])

        # MTRequest(api) 构造函数需要绑定真实连接，DealerSend+DealerSink 的
        # 整段逻辑迁移到 worker 内的复合操作。
        result = api.dealer_send(dealer_fields, wait_timeout=10.0, _timeout=15.0)

        if result.status == "send_failed":
            error = mt5_error()
            logger.error("ModifyPosition DealerSend failed login=%s position=%s err=%s desc=%s", login, position_id, error, get_mt5_error_message(error))
            return pb.UpdateOrderResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"修改持仓失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp()
            )

        if result.status == "wait_timeout":
            logger.error("ModifyPosition DealerSend timeout login=%s position=%s", login, position_id)
            return pb.UpdateOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="修改持仓超时",
                time_now=get_current_timestamp()
            )

        if result.retcode not in GOOD_RET_CODES:
            desc = get_mt5_retcode_desc(result.retcode)
            logger.error("ModifyPosition failed login=%s position=%s retcode=%s desc=%s", login, position_id, result.retcode, desc)
            return pb.UpdateOrderResponse(
                ret_code=result.retcode,
                ret_msg=f"修改持仓失败: {desc}",
                time_now=get_current_timestamp()
            )
        
        logger.info("ModifyPosition success login=%s position=%s", login, position_id)
        self._invalidate_user_cache(login)
        return pb.UpdateOrderResponse(
            ret_code=SUCCESS,
            ret_msg="持仓止损止盈修改成功",
            time_now=get_current_timestamp()
        )

    # ========== Dealer 请求方法 ==========
    
    @with_pool_connection
    def RequestFirst(self, request, context):
        """获取第一个 Dealer 请求"""
        logger.info("RequestFirst request")
        api = self.api
        
        try:
            req = mt5_call_with_timeout(
                lambda: api.DealerGet(),
                timeout=10,
                operation="DealerGet"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("RequestFirst timeout: %s", e)
            return pb.RequestFirstResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        if not req:
            return pb.RequestFirstResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="没有可用的请求",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        request_detail = build_mt_request(req)
        logger.info("RequestFirst success id=%s", request_detail.id)
        return pb.RequestFirstResponse(
            ret_code=SUCCESS,
            ret_msg="获取成功",
            time_now=get_current_timestamp(),
            result=request_detail
        )
    
    @with_pool_connection
    def RequestLock(self, request, context):
        """锁定 Dealer 请求"""
        logger.info("RequestLock request id=%s", request.id)
        
        if not request.id or request.id <= 0:
            return pb.RequestLockResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Request ID 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        api = self.api
        
        try:
            req = mt5_call_with_timeout(
                lambda: api.DealerLock(request.id),
                timeout=10,
                operation="DealerLock"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("RequestLock timeout: %s", e)
            return pb.RequestLockResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        if not req:
            return pb.RequestLockResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="请求不存在或已被锁定",
                time_now=get_current_timestamp(),
                result=pb.MTRequest()
            )
        
        request_detail = build_mt_request(req)
        logger.info("RequestLock success id=%s", request.id)
        return pb.RequestLockResponse(
            ret_code=SUCCESS,
            ret_msg="锁定成功",
            time_now=get_current_timestamp(),
            result=request_detail
        )
