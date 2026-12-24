import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from mt5_constants import TRADE_RETCODE_DONE
from mt5_utils import datetime_to_timestamp, get_current_timestamp
from services.trade_service import TradeService

router = APIRouter()


class SendOrderReq(BaseModel):
    login: int = Field(..., description="MT5 账户 login")
    symbol: str = Field(..., description="交易品种, 如 EURUSD")
    volume_lots: float = Field(..., description="手数, 如 0.01")
    order_type: str = Field(..., description="订单类型: buy/sell/buy_limit/sell_limit/buy_stop/sell_stop/buy_stop_limit/sell_stop_limit")
    price_order: float = Field(0.0, description="委托价格 (市价单填 0)")
    price_trigger: float = Field(0.0, description="Stop-Limit 触发价")
    price_sl: float = Field(0.0, description="止损价")
    price_tp: float = Field(0.0, description="止盈价")
    type_time: str = Field("", description="过期策略: GTC/DAY/SPECIFIED/SPECIFIED_DAY")
    expiration: str = Field("", description="挂单到期时间 ISO8601 格式, 如 2026-01-01T00:00:00Z")
    comment: str = Field("", description="备注")


class ModifyOrderReq(BaseModel):
    login: int = Field(..., description="账户 login")
    price_order: Optional[float] = Field(None, description="新挂单价格 (不传=不修改)")
    price_trigger: Optional[float] = Field(None, description="新触发价 (不传=不修改)")
    price_sl: Optional[float] = Field(None, description="新止损 (不传=不修改, 0=清除)")
    price_tp: Optional[float] = Field(None, description="新止盈 (不传=不修改, 0=清除)")
    type_time: str = Field("", description="过期策略: GTC/DAY/SPECIFIED/SPECIFIED_DAY (空=不修改)")
    time_expiration: int = Field(0, description="新到期 Unix 秒时间戳 (0=不修改)")
    expiration: str = Field("", description="新到期时间 ISO8601 (与 time_expiration 二选一)")
    comment: str = Field("", description="备注 (空=不修改)")


class ModifyPositionReq(BaseModel):
    login: int = Field(..., description="账户 login")
    price_sl: Optional[float] = Field(None, description="新止损 (不传=不修改, 0=清除)")
    price_tp: Optional[float] = Field(None, description="新止盈 (不传=不修改, 0=清除)")


class ClosePositionReq(BaseModel):
    login: int = Field(..., description="账户 login")
    volume_lots: float = Field(0.0, description="平仓手数 (0=全部平仓)")


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class SendOrderResp(BaseResp):
    order_ticket: int = 0
    deal_ticket: int = 0


class ClosePositionResp(BaseResp):
    order_ticket: int = 0
    deal_ticket: int = 0
    close_price: float = 0.0
    close_time: int = 0
    profit: float = 0.0
    profit_confirmed: bool = False


class DealerAnswerReq(BaseModel):
    retcode: int = Field(TRADE_RETCODE_DONE, description="返回码, 默认 TRADE_RETCODE_DONE=10009")
    volume_lots: float = Field(0.0, description="成交手数")
    price: float = Field(0.0, description="成交价格")
    comment: str = Field("", description="备注")


class MTRequestResp(BaseModel):
    ret_code: int = 0
    ret_msg: str = ""
    time_now: int = 0
    result: Dict[str, Any] = {}


def _dealer_headers(row: dict) -> dict[str, str] | None:
    dealer_ms = row.get("dealer_ms")
    if dealer_ms is None:
        return None
    return {"X-MT5-Dealer-Ms": f"{dealer_ms:.3f}"}


async def _execute_raw(request, method, payload):
    service = _svc(request)
    if service.dispatcher is None or (method == "CancelOrder" and not payload.login):
        return None, await run_in_threadpool(getattr(service, method), payload, HttpRpcContext())
    future = service.dispatcher.submit(method, payload, request.headers.get("idempotency-key"))
    return await asyncio.wrap_future(future), None


def _svc(req: Request) -> TradeService:
    svc = getattr(req.app.state, "trade_service", None)
    if svc is None:
        svc = TradeService(req.app.state.pool, req.app.state.cache)
        req.app.state.trade_service = svc
    return svc


@router.post("/orders", response_model=SendOrderResp, summary="下单 (SendOrder)")
async def send_order(body: SendOrderReq, request: Request, _=Depends(require_auth)):
    row, r = await _execute_raw(request, "SendOrder", RpcRequestProxy(**body.model_dump()))
    if row is not None:
        return JSONResponse(
            {
                "ret_code": row["code"],
                "ret_msg": row["message"],
                "time_now": get_current_timestamp(),
                "order_ticket": row.get("order_ticket", 0) or 0,
                "deal_ticket": row.get("deal_ticket", 0) or 0,
            },
            headers=_dealer_headers(row),
        )
    result = getattr(r, "result", None)
    return SendOrderResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        order_ticket=getattr(result, "order_ticket", 0) or 0,
        deal_ticket=getattr(result, "deal_ticket", 0) or 0,
    )


@router.patch("/orders/{order_ticket}", response_model=BaseResp, summary="修改挂单 (ModifyOrder)")
async def modify_order(
    order_ticket: int,
    body: ModifyOrderReq,
    request: Request,
    _=Depends(require_auth),
):
    exp_ts = body.time_expiration or (datetime_to_timestamp(body.expiration) // 1000 if body.expiration else 0)
    payload = RpcRequestProxy(
        login=body.login,
        order_ticket=order_ticket,
        price_order=body.price_order,
        price_trigger=body.price_trigger,
        price_sl=body.price_sl,
        price_tp=body.price_tp,
        type_time=body.type_time,
        time_expiration=exp_ts,
        comment=body.comment,
    )
    row, r = await _execute_raw(request, "ModifyOrder", payload)
    if row is not None:
        return JSONResponse(
            {
                "ret_code": row["code"],
                "ret_msg": row["message"],
                "time_now": get_current_timestamp(),
            },
            headers=_dealer_headers(row),
        )
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.patch("/positions/{position_ticket}", response_model=BaseResp, summary="修改持仓止损止盈 (ModifyPosition)")
async def modify_position(
    position_ticket: int,
    body: ModifyPositionReq,
    request: Request,
    _=Depends(require_auth),
):
    payload = RpcRequestProxy(
        login=body.login,
        position_ticket=position_ticket,
        price_sl=body.price_sl,
        price_tp=body.price_tp,
    )
    row, r = await _execute_raw(request, "ModifyPosition", payload)
    if row is not None:
        return JSONResponse(
            {
                "ret_code": row["code"],
                "ret_msg": row["message"],
                "time_now": get_current_timestamp(),
            },
            headers=_dealer_headers(row),
        )
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.delete("/orders/{order_ticket}", response_model=BaseResp, summary="撤销挂单 (CancelOrder)")
async def cancel_order(
    order_ticket: int,
    request: Request,
    login: int = Query(0, description="账户 login (可选，用于缓存失效及高并发路径)"),
    _=Depends(require_auth),
):
    row, r = await _execute_raw(request, "CancelOrder", RpcRequestProxy(order_ticket=order_ticket, login=login))
    if row is not None:
        return JSONResponse(
            {
                "ret_code": row["code"],
                "ret_msg": row["message"],
                "time_now": get_current_timestamp(),
            },
            headers=_dealer_headers(row),
        )
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.post("/positions/{position_ticket}/close", response_model=ClosePositionResp, summary="平仓 (ClosePosition)")
async def close_position(
    position_ticket: int,
    body: ClosePositionReq,
    request: Request,
    _=Depends(require_auth),
):
    data = body.model_dump()
    data["position_ticket"] = position_ticket
    row, r = await _execute_raw(request, "ClosePosition", RpcRequestProxy(**data))
    if row is not None:
        return JSONResponse(
            {
                "ret_code": row["code"],
                "ret_msg": row["message"],
                "time_now": get_current_timestamp(),
                "order_ticket": row.get("order_ticket", 0) or 0,
                "deal_ticket": row.get("deal_ticket", 0) or 0,
                "close_price": row.get("price", 0.0) or 0.0,
                "close_time": row.get("close_time", 0) or 0,
                "profit": row.get("profit", 0.0) or 0.0,
                "profit_confirmed": bool(row.get("profit_confirmed", False)),
            },
            headers=_dealer_headers(row),
        )
    result = getattr(r, "result", None)
    return ClosePositionResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        order_ticket=getattr(result, "order_ticket", 0) or 0,
        deal_ticket=getattr(result, "deal_ticket", 0) or 0,
        close_price=getattr(result, "close_price", 0.0) or 0.0,
        close_time=getattr(result, "close_time", 0) or 0,
        profit=getattr(result, "profit", 0.0) or 0.0,
        profit_confirmed=bool(getattr(result, "profit_confirmed", False)),
    )


@router.get("/dealer/requests/first", response_model=MTRequestResp, summary="获取队列首个 Dealer 请求 (DealerGetRequest)")
def dealer_get_request(request: Request, _=Depends(require_auth)):
    r = _svc(request).DealerGetRequest(RpcRequestProxy(), HttpRpcContext())
    result = {}
    inner = getattr(r, "result", None)
    if inner:
        try:
            from google.protobuf.json_format import MessageToDict
            result = MessageToDict(inner, preserving_proto_field_name=True)
        except Exception:
            result = {}
    return MTRequestResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.post("/dealer/requests/{request_id}/lock", response_model=MTRequestResp, summary="锁定 Dealer 请求 (DealerLockRequest)")
def dealer_lock_request(request_id: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).DealerLockRequest(RpcRequestProxy(request_id=request_id), HttpRpcContext())
    result = {}
    inner = getattr(r, "result", None)
    if inner:
        try:
            from google.protobuf.json_format import MessageToDict
            result = MessageToDict(inner, preserving_proto_field_name=True)
        except Exception:
            result = {}
    return MTRequestResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.post("/dealer/requests/{request_id}/answer", response_model=BaseResp, summary="确认/回复 Dealer 请求 (DealerAnswerRequest)")
def dealer_answer_request(request_id: int, body: DealerAnswerReq, request: Request, _=Depends(require_auth)):
    confirm = RpcRequestProxy(
        retcode=body.retcode,
        volume_lots=body.volume_lots,
        price=body.price,
        comment=body.comment,
    )
    r = _svc(request).DealerAnswerRequest(RpcRequestProxy(request_id=request_id, confirm=confirm), HttpRpcContext())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)
