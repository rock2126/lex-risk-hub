import asyncio
from starlette.concurrency import run_in_threadpool
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from mt5_utils import datetime_to_timestamp
from services.trade_service import TradeService

router = APIRouter()


class SendOrderReq(BaseModel):
    login: int = Field(..., description="MT5 账户 login")
    symbol: str = Field(..., description="交易品种, 如 EURUSD")
    volume: float = Field(..., description="手数, 如 0.01")
    type: str = Field(..., description="订单类型: buy/sell/buy_limit/sell_limit/buy_stop/sell_stop")
    price: float = Field(0.0, description="价格 (市价单填 0)")
    sl: float = Field(0.0, description="止损价")
    tp: float = Field(0.0, description="止盈价")
    comment: str = Field("", description="备注")
    expiration: str = Field("", description="挂单到期时间 ISO8601 格式, 如 2026-01-01T00:00:00Z")


class ClosePositionReq(BaseModel):
    login: int = Field(..., description="账户 login")
    volume: float = Field(0.0, description="平仓手数 (0=全部平仓)")


class UpdateOrderReq(BaseModel):
    login: int = Field(..., description="账户 login")
    price: float = Field(0.0, description="新挂单价格 (0=不修改)")
    sl: Optional[float] = Field(None, description="新止损 (不传=不修改, 0=清除)")
    tp: Optional[float] = Field(None, description="新止盈 (不传=不修改, 0=清除)")
    expiration: str = Field("", description="新到期时间 ISO8601 (不传=不修改)")


class BaseResp(BaseModel):
    dealer_ms: Optional[float] = None
    ret_code: int
    ret_msg: str
    time_now: int = 0


class SendOrderResp(BaseResp):
    order_id: int = 0
    deal_id: int = 0


class ClosePositionResp(BaseResp):
    order_id: int = 0
    deal_id: int = 0
    close_price: float = 0.0
    profit: float = 0.0
    profit_confirmed: bool = False


async def _execute(request, method, payload):
    service = _svc(request)
    if service.dispatcher is None or (method == "DeleteOrder" and not payload.login):
        return await run_in_threadpool(getattr(service, method), payload, _Ctx()), None
    from trade_dispatch import to_proto

    future = service.dispatcher.submit(method, payload, request.headers.get("idempotency-key"))
    result = await asyncio.wrap_future(future)
    return to_proto(method, result), result.get("dealer_ms")


def _svc(req: Request) -> TradeService:
    svc = getattr(req.app.state, "trade_service", None)
    if svc is None:
        svc = TradeService(req.app.state.pool, req.app.state.cache)
        req.app.state.trade_service = svc
    return svc


@router.post("/orders", response_model=SendOrderResp, summary="下单 (SendOrder)")
async def send_order(body: SendOrderReq, request: Request, _=Depends(require_auth)):
    r, elapsed = await _execute(request, "SendOrder", _R(**body.model_dump()))
    order_id = getattr(getattr(r, "result", None), "order_id", 0) or 0
    return SendOrderResp(
        dealer_ms=elapsed,
        deal_id=r.result.deal_id,
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        order_id=order_id,
    )


@router.post("/positions/{position}/close", response_model=ClosePositionResp, summary="平仓 (ClosePosition)")
async def close_position(
    position: int,
    body: ClosePositionReq,
    request: Request,
    _=Depends(require_auth),
):
    data = body.model_dump()
    data["position"] = position
    r, elapsed = await _execute(request, "ClosePosition", _R(**data))
    result = getattr(r, "result", None)
    return ClosePositionResp(
        dealer_ms=elapsed,
        deal_id=r.result.deal_id,
        profit_confirmed=r.result.profit_confirmed,
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        order_id=getattr(result, "order_id", 0) or 0,
        close_price=getattr(result, "close_price", 0.0) or 0.0,
        profit=getattr(result, "profit", 0.0) or 0.0,
    )


@router.delete("/orders/{order_id}", response_model=BaseResp, summary="删除挂单 (DeleteOrder)")
async def delete_order(
    order_id: int,
    request: Request,
    login: int = Query(0, description="账户 login (可选，用于缓存失效)"),
    _=Depends(require_auth),
):
    r, elapsed = await _execute(request, "DeleteOrder", _R(order_id=order_id, login=login))
    return BaseResp(dealer_ms=elapsed, ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.put("/orders/{order_id}", response_model=BaseResp, summary="修改挂单/持仓SLTP (UpdateOrder)")
async def update_order(
    order_id: int,
    body: UpdateOrderReq,
    request: Request,
    _=Depends(require_auth),
):
    # 保留 HasField 语义，区分未提供和显式清零。
    exp_ts = datetime_to_timestamp(body.expiration) // 1000 if body.expiration else 0
    order = _R(
        login=body.login,
        price_order=body.price,
        price_sl=body.sl,
        price_tp=body.tp,
        time_expiration=exp_ts,
        type_time="",
        comment="",
    )
    r, elapsed = await _execute(request, "UpdateOrder", _R(order_id=order_id, order=order))
    return BaseResp(dealer_ms=elapsed, ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


class RequestConfirmReq(BaseModel):
    retcode: int = Field(10009, description="返回码, 默认 TRADE_RETCODE_DONE=10009")
    volume: float = Field(0.0, description="手数")
    price: float = Field(0.0, description="价格")


class RequestSendReq(BaseModel):
    login: int = Field(..., description="账户 login")
    symbol: str = Field(..., description="品种")
    type: str = Field(..., description="订单类型: buy/sell/buy_limit/sell_limit/buy_stop/sell_stop")
    volume: float = Field(..., description="手数")
    price: float = Field(0.0, description="价格")
    sl: float = Field(0.0, description="止损")
    tp: float = Field(0.0, description="止盈")
    comment: str = Field("", description="备注")
    time_expiration: int = Field(0, description="到期时间戳")


class MTRequestResp(BaseModel):
    ret_code: int = 0
    ret_msg: str = ""
    time_now: int = 0
    result: Dict[str, Any] = {}


class DealerResp(BaseModel):
    ret_code: int = 0
    ret_msg: str = ""
    time_now: int = 0
    result: Dict[str, Any] = {}


@router.get("/requests/first", response_model=MTRequestResp, summary="获取第一个 Dealer 请求 (RequestFirst)")
def request_first(request: Request, _=Depends(require_auth)):
    r = _svc(request).RequestFirst(_R(), _Ctx())
    result = {}
    inner = getattr(r, "result", None)
    if inner:
        try:
            from google.protobuf.json_format import MessageToDict

            result = MessageToDict(inner, preserving_proto_field_name=True)
        except Exception:
            result = {}
    return MTRequestResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.post("/requests/{req_id}/lock", response_model=MTRequestResp, summary="锁定 Dealer 请求 (RequestLock)")
def request_lock(req_id: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).RequestLock(_R(id=req_id), _Ctx())
    result = {}
    inner = getattr(r, "result", None)
    if inner:
        try:
            from google.protobuf.json_format import MessageToDict

            result = MessageToDict(inner, preserving_proto_field_name=True)
        except Exception:
            result = {}
    return MTRequestResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.post("/requests/{req_id}/confirm", summary="确认 Dealer 请求 (RequestConfirm)")
def request_confirm(req_id: int, body: RequestConfirmReq, request: Request, _=Depends(require_auth)):
    confirm = _R(retcode=body.retcode, volume=body.volume, price=body.price)
    r = _svc(request).RequestConfirm(_R(id=req_id, confirm=confirm), _Ctx())
    return {"ret_code": r.ret_code, "ret_msg": r.ret_msg, "time_now": r.time_now}


@router.post("/requests/send", response_model=DealerResp, summary="发送 Dealer 请求 (RequestSend)")
def request_send(body: RequestSendReq, request: Request, _=Depends(require_auth)):
    dealer_req = _R(**body.model_dump())
    r = _svc(request).RequestSend(_R(request=dealer_req), _Ctx())
    result = {}
    inner = getattr(r, "result", None)
    if inner:
        try:
            from google.protobuf.json_format import MessageToDict

            result = MessageToDict(inner, preserving_proto_field_name=True)
        except Exception:
            result = {}
    return DealerResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)
