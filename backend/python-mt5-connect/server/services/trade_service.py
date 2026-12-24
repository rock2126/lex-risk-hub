import datetime as dt_mod
import logging
import math
import time
import uuid
from datetime import datetime
from functools import wraps
from typing import Optional

import pb2 as pb
from cache import CacheKeys, RedisCache
from connection_pool import MT5ConnectionPool
from mt5_constants import (
    MARKET_ORDER_TYPES,
    MT5_VOLUME_EXT_RATIO,
    MT5_VOLUME_EXT_SCALE,
    MT5_VOLUME_SCALE,
    ORDER_FILL_FOK,
    ORDER_FILL_RETURN,
    ORDER_STATE_FILLED,
    ORDER_STATES_INACTIVE_OK,
    ORDER_TIME_DAY,
    ORDER_TIME_GTC,
    ORDER_TIME_SPECIFIED,
    ORDER_TIME_SPECIFIED_DAY,
    ORDER_TYPE_BUY,
    ORDER_TYPE_SELL,
    POSITION_ACTION_SELL,
    TA_DEALER_ORD_MODIFY,
    TA_DEALER_ORD_PENDING,
    TA_DEALER_POS_EXECUTE,
    TA_DEALER_POS_MODIFY,
    TRADE_RETCODE_DONE,
)
from mt5_timeout import MT5TimeoutError, mt5_call_with_timeout
from mt5_utils import (
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    ERROR_NOT_FOUND,
    ERROR_TIMEOUT,
    GOOD_RET_CODES,
    SUCCESS,
    build_mt_request,
    get_current_timestamp,
    get_mt5_error_code,
    get_mt5_error_message,
    get_mt5_retcode_desc,
    get_mt5_retcode_hint,
    lots_to_volume,
    mt5_error,
    resolve_order_type,
)
from pb2 import mt5_service_pb2_grpc as rpc
from trade_command import resolve_order_time_int

from .base_service import BaseService, with_pool_connection

logger = logging.getLogger(__name__)


def _order_fields(order, expiration: int) -> dict:
    if order.login <= 0 or not order.symbol.strip():
        raise ValueError("Login/Symbol 参数无效")
    price_order = float(getattr(order, "price_order", 0.0))
    price_trigger = float(getattr(order, "price_trigger", 0.0))
    price_sl = float(getattr(order, "price_sl", 0.0))
    price_tp = float(getattr(order, "price_tp", 0.0))
    volume_lots = float(getattr(order, "volume_lots", 0.0))
    if not all(
        math.isfinite(x) and x >= 0
        for x in (volume_lots, price_order, price_trigger, price_sl, price_tp)
    ):
        raise ValueError("手数及价格必须是非负有限数")
    volume = lots_to_volume(volume_lots)
    if volume <= 0:
        raise ValueError("交易量低于请求精度")
    order_type_str = getattr(order, "order_type", "")
    order_type = int(resolve_order_type(order_type_str))
    market = order_type in MARKET_ORDER_TYPES or order_type_str.strip().lower() in {"buy", "sell", "op_buy", "op_sell", "0", "1"}
    if not market and price_order <= 0:
        raise ValueError("挂单必须提供委托价")
    if expiration < 0 or (market and expiration):
        raise ValueError("无效的订单到期时间")
    raw_type_time = (getattr(order, "type_time", "") or "").strip()
    if raw_type_time:
        type_time_val = resolve_order_time_int(raw_type_time)
        if type_time_val in (ORDER_TIME_SPECIFIED, ORDER_TIME_SPECIFIED_DAY) and expiration <= 0:
            raise ValueError("type_time=SPECIFIED 时必须提供有效的 expiration")
        if type_time_val == ORDER_TIME_GTC:
            expiration = 0
            type_time = ORDER_TIME_GTC
        elif type_time_val == ORDER_TIME_SPECIFIED:
            type_time = ORDER_TIME_SPECIFIED
        elif type_time_val == ORDER_TIME_SPECIFIED_DAY:
            type_time = ORDER_TIME_SPECIFIED_DAY
        else:
            type_time = ORDER_TIME_DAY
    else:
        type_time = ORDER_TIME_SPECIFIED if expiration else ORDER_TIME_GTC

    fields = dict(
        Login=order.login,
        Symbol=order.symbol,
        Volume=volume,
        Type=order_type,
        Action=TA_DEALER_POS_EXECUTE if market else TA_DEALER_ORD_PENDING,
        TypeFill=ORDER_FILL_FOK if market else ORDER_FILL_RETURN,
        TypeTime=type_time,
        PriceOrder=price_order,
        PriceSL=price_sl,
        PriceTP=price_tp,
    )
    if price_trigger > 0:
        fields["PriceTrigger"] = price_trigger
    if expiration:
        fields["TimeExpiration"] = expiration
    if order.comment:
        fields["Comment"] = order.comment
    return fields


def trade_entry(method):
    classic = with_pool_connection(method)

    @wraps(method)
    def invoke(self, request, context):
        if self.dispatcher is None or (method.__name__ == "CancelOrder" and not request.login):
            return classic(self, request, context)
        from trade_dispatch import trade_result_to_proto

        headers = dict(context.invocation_metadata()) if hasattr(context, "invocation_metadata") else {}
        future = self.dispatcher.submit(method.__name__, request, headers.get("idempotency-key"))
        if hasattr(context, "add_callback"):
            context.add_callback(future.cancel)
        return trade_result_to_proto(method.__name__, future.result())

    return invoke


class TradeService(BaseService, rpc.MT5ManagerServicer):
    METHODS = [
        "SendOrder",
        "ModifyOrder",
        "ModifyPosition",
        "CancelOrder",
        "ClosePosition",
        "DealerGetRequest",
        "DealerLockRequest",
        "DealerAnswerRequest",
    ]

    def __init__(self, pool: MT5ConnectionPool, cache: Optional[RedisCache] = None, *, lanes=0, pumping=None):
        super().__init__(pool)
        self._cache = cache
        self.dispatcher = None
        if lanes:
            from trade_dispatch import TradeDispatcher

            self.dispatcher = TradeDispatcher(pool, lanes, self._invalidate_user_cache, pumping=pumping)
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("TradeService initialized with %d methods, cache=%s", len(self.METHODS), cache_status)

    def shutdown(self):
        if self.dispatcher:
            self.dispatcher.shutdown()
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
                logger.debug("Invalidated trade caches for user %d", login)
            except Exception as e:
                logger.warning("Failed to invalidate user cache for %d: %s", login, e)

    @trade_entry
    def SendOrder(self, request, context):
        logger.info(
            "SendOrder request login=%s symbol=%s volume_lots=%s order_type=%s expiration=%s",
            request.login,
            request.symbol,
            request.volume_lots,
            request.order_type,
            getattr(request, "expiration", ""),
        )

        if request.login <= 0 or not request.symbol or not math.isfinite(request.volume_lots) or request.volume_lots <= 0:
            return pb.SendOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="login/symbol/volume_lots 参数无效",
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        api = self.api
        try:
            expiration = 0
            if request.expiration:
                expiration = int(datetime.fromisoformat(request.expiration.replace("Z", "+00:00")).timestamp())
                if expiration <= 0:
                    raise ValueError("无效的订单到期时间")
            order_fields = _order_fields(request, expiration)
        except (ValueError, OverflowError, OSError) as exc:
            return pb.SendOrderResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg=str(exc), time_now=get_current_timestamp()
            )

        result = api.dealer_send(order_fields, wait_timeout=10.0, _timeout=15.0)

        if result.status == "send_failed":
            error = mt5_error()
            logger.error(
                "SendOrder DealerSend failed login=%s symbol=%s volume_lots=%s order_type=%s err=%s desc=%s",
                request.login,
                request.symbol,
                request.volume_lots,
                request.order_type,
                error,
                get_mt5_error_message(error),
            )
            return pb.SendOrderResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"发送失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        if result.status == "wait_timeout":
            logger.error(
                "SendOrder timeout login=%s symbol=%s volume_lots=%s order_type=%s",
                request.login,
                request.symbol,
                request.volume_lots,
                request.order_type,
            )
            return pb.SendOrderResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="下单结果未知，请先核对订单和成交，勿重复下单",
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        if result.status == "sink_exception":
            retcode = result.retcode if result.retcode else ERROR_GENERIC
            hint = get_mt5_retcode_hint(retcode)
            ret_msg = (
                f"下单被拒: {result.message} "
                f"[login={request.login} symbol={request.symbol} "
                f"volume_lots={request.volume_lots} order_type={request.order_type}]"
            )
            if hint:
                ret_msg += f" 提示: {hint}"
            logger.error(
                "SendOrder dealer sink exception login=%s symbol=%s volume_lots=%s order_type=%s retcode=%s err=%s hint=%s",
                request.login,
                request.symbol,
                request.volume_lots,
                request.order_type,
                retcode,
                result.message,
                hint,
            )
            return pb.SendOrderResponse(
                ret_code=retcode,
                ret_msg=ret_msg,
                time_now=get_current_timestamp(),
                result=pb.SendOrderResponse.Result(),
            )

        order_ticket = getattr(result, "order_ticket", 0)
        deal_ticket = getattr(result, "deal_ticket", 0)
        logger.info("SendOrder success login=%s order_ticket=%s deal_ticket=%s", request.login, order_ticket, deal_ticket)
        self._invalidate_user_cache(request.login)
        return pb.SendOrderResponse(
            ret_code=SUCCESS,
            ret_msg="send order success",
            time_now=get_current_timestamp(),
            result=pb.SendOrderResponse.Result(order_ticket=order_ticket, deal_ticket=deal_ticket),
        )

    @trade_entry
    def ModifyOrder(self, request, context):
        """Modify an active pending order via TA_DEALER_ORD_MODIFY (pending orders only)."""
        logger.info("ModifyOrder request login=%s order_ticket=%s", request.login, request.order_ticket)

        if request.order_ticket <= 0:
            return pb.ModifyOrderResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="order_ticket 必须提供", time_now=get_current_timestamp()
            )

        api = self.api
        try:
            order = mt5_call_with_timeout(
                lambda: api.OrderRequest(request.order_ticket), timeout=10, operation="OrderRequest"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("ModifyOrder OrderRequest timeout: %s", e)
            return pb.ModifyOrderResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"MT5 API 超时: {e}", time_now=get_current_timestamp()
            )

        if not order:
            return pb.ModifyOrderResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg=f"挂单 {request.order_ticket} 不存在（若需修改持仓 SL/TP 请调用 ModifyPosition）",
                time_now=get_current_timestamp(),
            )

        if request.login > 0 and int(order.Login) != request.login:
            return pb.ModifyOrderResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="订单不属于指定账户", time_now=get_current_timestamp()
            )

        order_state = int(getattr(order, "State", 0))
        if order_state == ORDER_STATE_FILLED:
            return pb.ModifyOrderResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="订单已成交，请使用 ModifyPosition 修改持仓止损止盈",
                time_now=get_current_timestamp(),
            )

        price_order = float(order.PriceOrder)
        if request.HasField("price_order"):
            if not math.isfinite(request.price_order) or request.price_order <= 0:
                return pb.ModifyOrderResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg="挂单 price_order 必须大于 0", time_now=get_current_timestamp()
                )
            price_order = float(request.price_order)

        price_trigger = float(getattr(order, "PriceTrigger", 0.0))
        if request.HasField("price_trigger"):
            if not math.isfinite(request.price_trigger) or request.price_trigger < 0:
                return pb.ModifyOrderResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg="price_trigger 无效", time_now=get_current_timestamp()
                )
            price_trigger = float(request.price_trigger)

        price_sl = float(getattr(order, "PriceSL", 0.0))
        if request.HasField("price_sl"):
            if not math.isfinite(request.price_sl) or request.price_sl < 0:
                return pb.ModifyOrderResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg="price_sl 无效", time_now=get_current_timestamp()
                )
            price_sl = float(request.price_sl)

        price_tp = float(getattr(order, "PriceTP", 0.0))
        if request.HasField("price_tp"):
            if not math.isfinite(request.price_tp) or request.price_tp < 0:
                return pb.ModifyOrderResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg="price_tp 无效", time_now=get_current_timestamp()
                )
            price_tp = float(request.price_tp)

        type_time_val = int(getattr(order, "TypeTime", ORDER_TIME_GTC))
        time_expiration = int(getattr(order, "TimeExpiration", 0))
        raw_type_time = (request.type_time or "").strip()
        if raw_type_time:
            try:
                parsed_tif = resolve_order_time_int(raw_type_time)
            except ValueError as exc:
                return pb.ModifyOrderResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg=str(exc), time_now=get_current_timestamp()
                )
            if parsed_tif == ORDER_TIME_GTC:
                type_time_val = ORDER_TIME_GTC
                time_expiration = 0
            elif parsed_tif in (ORDER_TIME_SPECIFIED, ORDER_TIME_SPECIFIED_DAY):
                if request.time_expiration <= 0:
                    return pb.ModifyOrderResponse(
                        ret_code=ERROR_INVALID_PARAM,
                        ret_msg="type_time=SPECIFIED 时必须提供有效的 time_expiration",
                        time_now=get_current_timestamp(),
                    )
                type_time_val = parsed_tif
                time_expiration = int(request.time_expiration)
            else:
                type_time_val = ORDER_TIME_DAY
                time_expiration = int(request.time_expiration)
        elif request.time_expiration > 0:
            type_time_val = ORDER_TIME_SPECIFIED
            time_expiration = int(request.time_expiration)

        dealer_fields = {
            "Action": TA_DEALER_ORD_MODIFY,
            "Login": int(order.Login),
            "Symbol": str(order.Symbol),
            "Order": request.order_ticket,
            "Type": int(order.Type),
            "PriceOrder": price_order,
            "PriceTrigger": price_trigger,
            "PriceSL": price_sl,
            "PriceTP": price_tp,
            "TypeTime": type_time_val,
            "TimeExpiration": time_expiration,
            "Volume": int(getattr(order, "VolumeCurrent", 0)),
            "Comment": request.comment if request.comment else str(getattr(order, "Comment", "")),
        }

        result = api.dealer_send(dealer_fields, wait_timeout=10.0, _timeout=15.0)
        if result.status == "send_failed":
            error = mt5_error()
            logger.error(
                "ModifyOrder DealerSend failed order_ticket=%s err=%s desc=%s",
                request.order_ticket,
                error,
                get_mt5_error_message(error),
            )
            return pb.ModifyOrderResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"修改挂单失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
            )
        if result.status == "wait_timeout":
            logger.error("ModifyOrder timeout order_ticket=%s", request.order_ticket)
            return pb.ModifyOrderResponse(
                ret_code=ERROR_TIMEOUT, ret_msg="修改挂单超时，请核对挂单状态", time_now=get_current_timestamp()
            )
        if result.status == "sink_exception" or result.retcode not in GOOD_RET_CODES:
            retcode = result.retcode if result.retcode else ERROR_GENERIC
            desc = get_mt5_retcode_desc(retcode)
            logger.error("ModifyOrder rejected order_ticket=%s retcode=%s desc=%s", request.order_ticket, retcode, desc)
            return pb.ModifyOrderResponse(
                ret_code=retcode, ret_msg=f"修改挂单失败: {desc}", time_now=get_current_timestamp()
            )

        logger.info("ModifyOrder success order_ticket=%s", request.order_ticket)
        self._invalidate_user_cache(int(order.Login))
        return pb.ModifyOrderResponse(ret_code=SUCCESS, ret_msg="挂单修改成功", time_now=get_current_timestamp())

    @trade_entry
    def ModifyPosition(self, request, context):
        """Modify an open position's SL/TP via TA_DEALER_POS_MODIFY (positions only)."""
        login = request.login
        position_ticket = request.position_ticket
        logger.info("ModifyPosition request login=%s position_ticket=%s", login, position_ticket)

        if login <= 0 or position_ticket <= 0:
            return pb.ModifyPositionResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="login 和 position_ticket 必须提供",
                time_now=get_current_timestamp(),
            )

        api = self.api
        try:
            positions = mt5_call_with_timeout(
                lambda: api.PositionRequestByTickets([position_ticket]),
                timeout=30,
                operation="PositionRequestByTickets",
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error(
                "ModifyPosition PositionRequestByTickets timeout login=%s position_ticket=%s: %s",
                login,
                position_ticket,
                e,
            )
            return pb.ModifyPositionResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"MT5 API 超时: {e}", time_now=get_current_timestamp()
            )

        target_pos = None
        for pos in positions or []:
            if int(pos.Position) == position_ticket and int(pos.Login) == login:
                target_pos = pos
                break

        if not target_pos:
            logger.error("ModifyPosition position not found login=%s position_ticket=%s", login, position_ticket)
            return pb.ModifyPositionResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg=f"持仓 {position_ticket} 不存在",
                time_now=get_current_timestamp(),
            )

        price_sl = float(target_pos.PriceSL)
        if request.HasField("price_sl"):
            if not math.isfinite(request.price_sl) or request.price_sl < 0:
                return pb.ModifyPositionResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg="price_sl 无效", time_now=get_current_timestamp()
                )
            price_sl = float(request.price_sl)

        price_tp = float(target_pos.PriceTP)
        if request.HasField("price_tp"):
            if not math.isfinite(request.price_tp) or request.price_tp < 0:
                return pb.ModifyPositionResponse(
                    ret_code=ERROR_INVALID_PARAM, ret_msg="price_tp 无效", time_now=get_current_timestamp()
                )
            price_tp = float(request.price_tp)

        dealer_fields = {
            "Action": TA_DEALER_POS_MODIFY,
            "Login": login,
            "Symbol": target_pos.Symbol,
            "Position": position_ticket,
            "Type": int(target_pos.Action),
            "Volume": (
                int(target_pos.VolumeExt // MT5_VOLUME_EXT_RATIO)
                if getattr(target_pos, "VolumeExt", 0) > 0
                else int(target_pos.Volume)
            ),
            "PriceOrder": float(target_pos.PriceOpen),
            "PriceSL": price_sl,
            "PriceTP": price_tp,
        }

        logger.info(
            "ModifyPosition sending TA_DEALER_POS_MODIFY login=%s position_ticket=%s SL=%s TP=%s",
            login,
            position_ticket,
            price_sl,
            price_tp,
        )

        result = api.dealer_send(dealer_fields, wait_timeout=10.0, _timeout=15.0)
        if result.status == "send_failed":
            error = mt5_error()
            logger.error(
                "ModifyPosition DealerSend failed login=%s position_ticket=%s err=%s desc=%s",
                login,
                position_ticket,
                error,
                get_mt5_error_message(error),
            )
            return pb.ModifyPositionResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"修改持仓失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
            )
        if result.status == "wait_timeout":
            logger.error("ModifyPosition DealerSend timeout login=%s position_ticket=%s", login, position_ticket)
            return pb.ModifyPositionResponse(
                ret_code=ERROR_TIMEOUT, ret_msg="修改持仓超时", time_now=get_current_timestamp()
            )
        if result.status == "sink_exception" or result.retcode not in GOOD_RET_CODES:
            retcode = result.retcode if result.retcode else ERROR_GENERIC
            desc = get_mt5_retcode_desc(retcode)
            logger.error(
                "ModifyPosition failed login=%s position_ticket=%s retcode=%s desc=%s",
                login,
                position_ticket,
                retcode,
                desc,
            )
            return pb.ModifyPositionResponse(
                ret_code=retcode, ret_msg=f"修改持仓失败: {desc}", time_now=get_current_timestamp()
            )

        logger.info("ModifyPosition success login=%s position_ticket=%s", login, position_ticket)
        self._invalidate_user_cache(login)
        return pb.ModifyPositionResponse(
            ret_code=SUCCESS, ret_msg="持仓止损止盈修改成功", time_now=get_current_timestamp()
        )

    @trade_entry
    def ClosePosition(self, request, context):
        trace_id = uuid.uuid4().hex[:8]
        step = 0

        def _log(level, msg, *args):
            nonlocal step
            step += 1
            prefix = f"[平仓追踪={trace_id}][步骤{step:02d}] "
            getattr(logger, level)(prefix + msg, *args)

        _log(
            "info",
            "收到平仓请求: login=%s position_ticket=%s volume_lots=%s",
            request.login,
            request.position_ticket,
            request.volume_lots,
        )

        if not request.login or request.login <= 0:
            _log("warning", "参数校验失败: login 无效, login=%s", request.login)
            return pb.ClosePositionResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login ID 必须提供",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )
        if not request.position_ticket or request.position_ticket <= 0:
            _log("warning", "参数校验失败: position_ticket 无效, position_ticket=%s", request.position_ticket)
            return pb.ClosePositionResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="position_ticket 必须提供",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        api = self.api
        try:
            positions = mt5_call_with_timeout(
                lambda: api.PositionRequestByTickets([request.position_ticket]),
                timeout=30,
                operation="PositionRequestByTickets",
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            _log("error", "查询持仓超时: login=%s position_ticket=%s 错误=%s", request.login, request.position_ticket, e)
            return pb.ClosePositionResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        target_position = None
        for pos in positions or []:
            if pos.Position == request.position_ticket and pos.Login == request.login:
                target_position = pos
                break

        if not target_position:
            _log("warning", "目标持仓不存在: position_ticket=%s", request.position_ticket)
            return pb.ClosePositionResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg=f"持仓 {request.position_ticket} 不存在",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        close_type = ORDER_TYPE_SELL
        if int(target_position.Action) == POSITION_ACTION_SELL:
            close_type = ORDER_TYPE_BUY

        if not math.isfinite(request.volume_lots) or request.volume_lots < 0:
            return pb.ClosePositionResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="平仓量无效", time_now=get_current_timestamp()
            )
        if request.volume_lots > 0:
            close_volume = lots_to_volume(request.volume_lots)
            close_volume_ext = lots_to_volume(request.volume_lots, MT5_VOLUME_EXT_SCALE)
        else:
            close_volume = (
                target_position.Volume
                if target_position.Volume
                else int(target_position.VolumeExt // MT5_VOLUME_EXT_RATIO)
            )
            close_volume_ext = (
                target_position.VolumeExt if target_position.VolumeExt else close_volume * MT5_VOLUME_EXT_RATIO
            )

        available_ext = target_position.VolumeExt or target_position.Volume * MT5_VOLUME_EXT_RATIO
        if close_volume_ext <= 0 or close_volume_ext > available_ext:
            return pb.ClosePositionResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="平仓量超出持仓范围", time_now=get_current_timestamp()
            )
        close_lots = close_volume / float(MT5_VOLUME_SCALE)
        position_lots = (
            (target_position.VolumeExt / float(MT5_VOLUME_EXT_SCALE))
            if target_position.VolumeExt
            else (target_position.Volume or 0) / float(MT5_VOLUME_SCALE)
        )

        order_fields = {
            "Action": TA_DEALER_POS_EXECUTE,
            "TypeFill": ORDER_FILL_FOK,
            "TypeTime": ORDER_TIME_GTC,
            "Login": request.login,
            "Symbol": target_position.Symbol,
            "Type": close_type,
            "Volume": close_volume,
            "VolumeExt": close_volume_ext,
            "PriceOrder": 0,
            "Position": request.position_ticket,
            "Comment": f"Close position {request.position_ticket}",
        }

        result = api.dealer_send(order_fields, wait_timeout=10.0, _timeout=15.0)

        if result.status == "send_failed":
            error = mt5_error()
            _log(
                "error",
                "DealerSend 失败: login=%s position_ticket=%s 平仓手数=%s 错误=%s",
                request.login,
                request.position_ticket,
                close_lots,
                error,
            )
            return pb.ClosePositionResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"平仓失败: {get_mt5_error_message(error) if error else 'DealerSend failed'}",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        if result.status == "wait_timeout":
            _log(
                "error",
                "等待 Dealer 回调超时: login=%s position_ticket=%s 平仓手数=%s",
                request.login,
                request.position_ticket,
                close_lots,
            )
            return pb.ClosePositionResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="平仓结果未知，请核对持仓和成交，勿重复平仓",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        if result.status == "sink_exception":
            retcode = result.retcode if result.retcode else ERROR_GENERIC
            hint = get_mt5_retcode_hint(retcode)
            ret_msg = (
                f"平仓被拒: {result.message} [login={request.login} position_ticket={request.position_ticket} "
                f"平仓手数={close_lots:g} 持仓手数={position_lots:g}]"
            )
            if hint:
                ret_msg += f" 提示: {hint}"
            return pb.ClosePositionResponse(
                ret_code=retcode,
                ret_msg=ret_msg,
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        if result.retcode not in GOOD_RET_CODES:
            return pb.ClosePositionResponse(
                ret_code=result.retcode,
                ret_msg=f"平仓失败: retcode={result.retcode} 平仓手数={close_lots:g} 持仓手数={position_lots:g}",
                time_now=get_current_timestamp(),
                result=pb.ClosePositionResponse.Result(),
            )

        from dealer_batch import enrich_close_deal_settlements

        order_ticket = getattr(result, "order_ticket", 0)
        deal_ticket = getattr(result, "deal_ticket", 0)
        settlement = dict(
            login=request.login,
            order_ticket=order_ticket,
            deal_ticket=deal_ticket,
            volume_ext=close_volume_ext,
        )
        enrich_close_deal_settlements(api, [settlement])
        profit = settlement.get("profit", 0.0)

        _log(
            "info",
            "平仓完成: login=%s position_ticket=%s order_ticket=%s deal_ticket=%s profit=%s",
            request.login,
            request.position_ticket,
            order_ticket,
            deal_ticket,
            profit,
        )
        self._invalidate_user_cache(request.login)
        return pb.ClosePositionResponse(
            ret_code=SUCCESS,
            ret_msg="平仓成功",
            time_now=get_current_timestamp(),
            result=pb.ClosePositionResponse.Result(
                order_ticket=order_ticket,
                deal_ticket=deal_ticket,
                close_price=result.price,
                close_time=settlement.get("close_time", 0),
                profit_confirmed=settlement.get("profit_confirmed", False),
                profit=profit,
            ),
        )

    @trade_entry
    def CancelOrder(self, request, context):
        """Cancel an active pending order via MT5 OrderCancel (never administrative OrderDelete)."""
        logger.info("CancelOrder request order_ticket=%s login=%s", request.order_ticket, getattr(request, "login", 0))

        if not request.order_ticket or request.order_ticket <= 0:
            return pb.CancelOrderResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="order_ticket 必须提供", time_now=get_current_timestamp()
            )

        api = self.api
        login = getattr(request, "login", 0) or 0

        try:
            cancel_ok = mt5_call_with_timeout(
                lambda: api.OrderCancel(request.order_ticket), timeout=10, operation="OrderCancel"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("CancelOrder timeout order_ticket=%s: %s", request.order_ticket, e)
            return pb.CancelOrderResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"MT5 API 超时: {e}", time_now=get_current_timestamp()
            )

        if not cancel_ok:
            error = mt5_error()
            error_msg = error[2] if error and len(error) > 2 else "OrderCancel failed"
            if error_msg == "Not found" or (error and get_mt5_error_code(error) == ERROR_NOT_FOUND):
                hist_state = None
                try:
                    hist = mt5_call_with_timeout(
                        lambda: api.HistoryRequestByTickets([request.order_ticket]),
                        timeout=10,
                        operation="HistoryRequestByTickets",
                    )
                    if isinstance(hist, (list, tuple)) and hist:
                        hist_state = int(getattr(hist[0], "State", -1))
                except MT5TimeoutError as e:
                    self._mark_conn_poisoned(e.operation)
                    logger.warning(
                        "CancelOrder order_ticket=%s history disambiguation timeout: %s", request.order_ticket, e
                    )
                except Exception as e:
                    logger.warning(
                        "CancelOrder order_ticket=%s history disambiguation failed: %s", request.order_ticket, e
                    )

                if hist_state in ORDER_STATES_INACTIVE_OK:
                    logger.warning(
                        "CancelOrder order_ticket=%s already canceled/expired (state=%s), idempotent success",
                        request.order_ticket,
                        hist_state,
                    )
                elif hist_state == ORDER_STATE_FILLED:
                    logger.warning("CancelOrder order_ticket=%s is FILLED (position exists), rejecting", request.order_ticket)
                    return pb.CancelOrderResponse(
                        ret_code=ERROR_INVALID_PARAM,
                        ret_msg="订单已成交，无法撤单（持仓已生成，请用 ClosePosition 平仓）",
                        time_now=get_current_timestamp(),
                    )
                else:
                    logger.warning(
                        "CancelOrder order_ticket=%s not in open/history (hist_state=%s), rejecting",
                        request.order_ticket,
                        hist_state,
                    )
                    return pb.CancelOrderResponse(
                        ret_code=ERROR_NOT_FOUND, ret_msg="订单不存在或不在可撤销状态", time_now=get_current_timestamp()
                    )
            else:
                logger.error(
                    "CancelOrder failed order_ticket=%s err=%s desc=%s",
                    request.order_ticket,
                    error,
                    get_mt5_error_message(error),
                )
                return pb.CancelOrderResponse(
                    ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                    ret_msg=get_mt5_error_message(error) if error else error_msg,
                    time_now=get_current_timestamp(),
                )

        logger.info("CancelOrder success order_ticket=%s login=%s", request.order_ticket, login)
        if login:
            self._invalidate_user_cache(login)
        return pb.CancelOrderResponse(ret_code=SUCCESS, ret_msg="撤单成功", time_now=get_current_timestamp())

    @with_pool_connection
    def DealerGetRequest(self, request, context):
        logger.info("DealerGetRequest")
        api = self.api
        try:
            req = mt5_call_with_timeout(lambda: api.DealerGet(), timeout=10, operation="DealerGet")
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("DealerGetRequest timeout: %s", e)
            return pb.DealerGetRequestResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTRequest(),
            )

        if not req:
            return pb.DealerGetRequestResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg="没有可用的 Dealer 请求",
                time_now=get_current_timestamp(),
                result=pb.MTRequest(),
            )

        request_detail = build_mt_request(req)
        logger.info("DealerGetRequest success request_id=%s", request_detail.id)
        return pb.DealerGetRequestResponse(
            ret_code=SUCCESS, ret_msg="获取成功", time_now=get_current_timestamp(), result=request_detail
        )

    @with_pool_connection
    def DealerLockRequest(self, request, context):
        logger.info("DealerLockRequest request_id=%s", request.request_id)

        if not request.request_id or request.request_id <= 0:
            return pb.DealerLockRequestResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="request_id 必须提供",
                time_now=get_current_timestamp(),
                result=pb.MTRequest(),
            )

        api = self.api
        try:
            req = mt5_call_with_timeout(lambda: api.DealerLock(request.request_id), timeout=10, operation="DealerLock")
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("DealerLockRequest timeout: %s", e)
            return pb.DealerLockRequestResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.MTRequest(),
            )

        if not req:
            return pb.DealerLockRequestResponse(
                ret_code=ERROR_NOT_FOUND,
                ret_msg="请求不存在或已被锁定",
                time_now=get_current_timestamp(),
                result=pb.MTRequest(),
            )

        request_detail = build_mt_request(req)
        logger.info("DealerLockRequest success request_id=%s", request.request_id)
        return pb.DealerLockRequestResponse(
            ret_code=SUCCESS, ret_msg="锁定成功", time_now=get_current_timestamp(), result=request_detail
        )

    @with_pool_connection
    def DealerAnswerRequest(self, request, context):
        logger.info("DealerAnswerRequest request_id=%s", request.request_id)

        if not request.request_id or request.request_id <= 0:
            return pb.DealerAnswerRequestResponse(
                ret_code=ERROR_INVALID_PARAM, ret_msg="request_id 必须提供", time_now=get_current_timestamp()
            )

        api = self.api
        pending = mt5_call_with_timeout(lambda: api.RequestGet(request.request_id), timeout=10, operation="RequestGet")
        if not pending or int(pending.ID) != request.request_id:
            return pb.DealerAnswerRequestResponse(
                ret_code=ERROR_NOT_FOUND, ret_msg="请求不存在", time_now=get_current_timestamp()
            )
        req_confirm = request.confirm
        confirm_fields = {
            "ID": request.request_id,
            "Retcode": req_confirm.retcode if req_confirm.retcode else TRADE_RETCODE_DONE,
            "Volume": lots_to_volume(req_confirm.volume_lots) if req_confirm.volume_lots else 0,
            "Price": req_confirm.price if req_confirm.price else 0,
        }

        if not api.dealer_answer(confirm_fields):
            error = mt5_error()
            logger.error(
                "DealerAnswerRequest failed request_id=%s err=%s desc=%s",
                request.request_id,
                error,
                get_mt5_error_message(error),
            )
            return pb.DealerAnswerRequestResponse(
                ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                ret_msg=f"应答失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
            )

        logger.info("DealerAnswerRequest success request_id=%s", request.request_id)
        return pb.DealerAnswerRequestResponse(ret_code=SUCCESS, ret_msg="应答成功", time_now=get_current_timestamp())
