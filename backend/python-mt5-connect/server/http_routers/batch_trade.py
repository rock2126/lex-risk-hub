from collections import defaultdict
from typing import Any, Dict, List

import pb2 as pb
from fastapi import APIRouter, Body, Depends, Request
from google.protobuf.json_format import MessageToDict
from pydantic import BaseModel, Field

from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from mt5_utils import ERROR_GENERIC, ERROR_INVALID_PARAM, SUCCESS
from services.batch_trade_service import BatchTradeService

router = APIRouter()


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class BatchSendOrdersResp(BaseResp):
    results: List[Dict[str, Any]] = []


class BatchCancelOrdersResp(BaseResp):
    results: List[Dict[str, Any]] = []


class BatchClosePositionsResp(BaseResp):
    results: List[Dict[str, Any]] = []


class CopyTradeResp(BaseResp):
    results: List[Dict[str, Any]] = []


class BatchCancelOrdersReq(BaseModel):
    order_tickets: List[int] = Field(..., description="挂单 ticket 列表")
    login: int = Field(0, description="账户 login (可选，用于缓存失效)")


class BatchClosePositionItem(BaseModel):
    login: int = Field(..., description="账户 login")
    position_ticket: int = Field(..., description="持仓 ticket")
    volume_lots: float = Field(0.0, ge=0, allow_inf_nan=False, description="平仓手数 (0=全部平仓)")


class BatchClosePositionsReq(BaseModel):
    positions: List[BatchClosePositionItem] = Field(..., description="批量平仓列表")


class CopyTradeReq(BaseModel):
    master_login: int = Field(..., description="信号源账户 login")
    follower_logins: List[int] = Field(..., description="跟随账户 login 列表")
    master_position_ticket: int = Field(0, description="信号源持仓 ticket（跟单目标持仓；不传则必须传 symbol）")
    symbol: str = Field("", description="交易品种（留空则从 master_position_ticket 对应持仓获取）")
    volume_multiplier: float = Field(1.0, description="跟单倍数 (0.5=50%, 2.0=200%)")
    fixed_volume_lots: float = Field(0.0, description="固定跟单手数，>0 时优先于 volume_multiplier")
    direction: str = Field("same", description="跟单方向: same(同向)/reverse(反向)")


class CopyCloseReq(BaseModel):
    master_login: int = Field(..., description="信号源账户 login")
    follower_logins: List[int] = Field(..., description="跟随账户 login 列表")
    master_position_ticket: int = Field(..., description="开仓跟单时的主仓 ticket（按 comment 定位跟随仓）")
    volume_lots: float = Field(0.0, description=">0 部分平仓手数，0=全平")


class BatchSendOrderItem(BaseModel):
    login: int = Field(..., description="账户 login")
    symbol: str = Field(..., description="品种")
    volume_lots: float = Field(..., description="手数")
    order_type: str = Field(..., description="订单类型: buy/sell/buy_limit/sell_limit/buy_stop/sell_stop")
    price_order: float = Field(0.0, description="委托价格 (市价=0)")
    price_trigger: float = Field(0.0, description="Stop-Limit 触发价")
    price_sl: float = Field(0.0, description="止损")
    price_tp: float = Field(0.0, description="止盈")
    type_time: str = Field("", description="过期策略: GTC/DAY/SPECIFIED/SPECIFIED_DAY")
    expiration: str = Field("", description="到期时间 ISO8601")
    comment: str = Field("", description="备注")


class BatchSendOrdersReq(BaseModel):
    orders: List[BatchSendOrderItem] = Field(..., description="批量下单列表")


def _svc(req: Request) -> BatchTradeService:
    svc = getattr(req.app.state, "batch_trade_service", None)
    if svc is None:
        svc = BatchTradeService(req.app.state.pool, cache=req.app.state.cache)
        req.app.state.batch_trade_service = svc
    return svc


def _extract_results(r) -> List[Dict[str, Any]]:
    inner = getattr(getattr(r, "result", None), "results", []) or []
    return [
        MessageToDict(x, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)
        for x in inner
    ]


@router.post("/orders", response_model=BatchSendOrdersResp, summary="批量下单 (BatchSendOrders)")
def batch_send_orders(body: BatchSendOrdersReq, request: Request, _=Depends(require_auth)):
    orders = [pb.SendOrderRequest(**item.model_dump()) for item in body.orders]
    r = _svc(request).BatchSendOrders(pb.BatchSendOrdersRequest(orders=orders), HttpRpcContext())
    return BatchSendOrdersResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        results=_extract_results(r),
    )


@router.delete("/orders", response_model=BatchCancelOrdersResp, summary="批量撤销挂单 (BatchCancelOrders)")
def batch_cancel_orders(request: Request, body: BatchCancelOrdersReq = Body(...), _=Depends(require_auth)):
    r = _svc(request).BatchCancelOrders(RpcRequestProxy(**body.model_dump()), HttpRpcContext())
    return BatchCancelOrdersResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        results=_extract_results(r),
    )


@router.post("/positions/close", response_model=BatchClosePositionsResp, summary="批量平仓 (BatchClosePositions)")
def batch_close_positions(body: BatchClosePositionsReq, request: Request, _=Depends(require_auth)):
    groups = defaultdict(list)
    seen = set()
    for item in body.positions:
        if item.position_ticket in seen or item.login <= 0 or item.position_ticket <= 0:
            return BatchClosePositionsResp(ret_code=ERROR_INVALID_PARAM, ret_msg="无效账号、持仓编号或重复持仓")
        seen.add(item.position_ticket)
        groups[item.login, item.volume_lots].append(item.position_ticket)
    if not groups:
        return BatchClosePositionsResp(ret_code=ERROR_INVALID_PARAM, ret_msg="positions 列表为空")
    svc = _svc(request)
    results = {}
    last_time_now = 0
    for (login, volume_lots), tickets in groups.items():
        req = pb.BatchClosePositionsRequest(login=login, position_tickets=tickets, volume_lots=volume_lots)
        reply = svc.BatchClosePositions(req, HttpRpcContext())
        last_time_now = reply.time_now
        for row in _extract_results(reply):
            results[int(row["position_ticket"])] = row
        for ticket in tickets:
            results.setdefault(ticket, dict(position_ticket=str(ticket), success=False, error=reply.ret_msg))
    ordered = [results[item.position_ticket] for item in body.positions]
    succeeded = sum(row["success"] for row in ordered)
    return BatchClosePositionsResp(
        ret_code=SUCCESS if succeeded else ERROR_GENERIC,
        time_now=last_time_now,
        ret_msg=f"批量平仓完成，成功{succeeded}，失败{len(ordered) - succeeded}",
        results=ordered,
    )


@router.post("/copy-trade", response_model=CopyTradeResp, summary="跟单开仓 (CopyTrade)")
def copy_trade(body: CopyTradeReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).CopyTrade(RpcRequestProxy(**body.model_dump()), HttpRpcContext())
    return CopyTradeResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        results=_extract_results(r),
    )


@router.post("/copy-close", response_model=CopyTradeResp, summary="跟单平仓 (CopyClose)")
def copy_close(body: CopyCloseReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).CopyClose(RpcRequestProxy(**body.model_dump()), HttpRpcContext())
    return CopyTradeResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        results=_extract_results(r),
    )
