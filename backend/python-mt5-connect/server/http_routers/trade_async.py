from collections import defaultdict
from typing import Any, Dict, List

import pb2 as pb
from google.protobuf.json_format import MessageToDict

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from mt5_utils import ERROR_GENERIC, ERROR_INVALID_PARAM, SUCCESS
from services.async_trade_service import AsyncTradeService

router = APIRouter()


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class BatchCloseResp(BaseResp):
    results: List[Dict[str, Any]] = []


class BatchDeleteOrdersReq(BaseModel):
    order_ids: List[int] = Field(..., description="挂单 ticket 列表")
    login: int = Field(0, description="账户 login (可选，用于缓存失效)")


class BatchCloseItem(BaseModel):
    login: int = Field(..., description="账户 login")
    position: int = Field(..., description="持仓 ticket")
    volume: float = Field(0.0, ge=0, allow_inf_nan=False, description="平仓手数 (0=全部平仓)")


class BatchCloseReq(BaseModel):
    positions: List[BatchCloseItem] = Field(..., description="批量平仓列表")


class CopyTradeReq(BaseModel):
    master_login: int = Field(..., description="信号源账户 login")
    follower_logins: List[int] = Field(..., description="跟随账户 login 列表")
    master_position: int = Field(0, description="信号源持仓 ticket（跟单目标持仓；不传则必须传 symbol）")
    symbol: str = Field("", description="交易品种（留空则从 master_position 对应持仓获取）")
    volume_multiplier: float = Field(1.0, description="跟单倍数 (0.5=50%, 2.0=200%)")
    lots: float = Field(0.0, description="固定跟单手数，>0 时优先于 volume_multiplier")
    direction: str = Field("same", description="跟单方向: same(同向)/reverse(反向)")


class CopyCloseReq(BaseModel):
    master_login: int = Field(..., description="信号源账户 login")
    follower_logins: List[int] = Field(..., description="跟随账户 login 列表")
    master_position: int = Field(..., description="开仓跟单时的主仓 ticket（按 comment 定位跟随仓）")
    lots: float = Field(0.0, description=">0 部分平仓手数，0=全平")


class BatchSendOrderItem(BaseModel):
    login: int = Field(..., description="账户 login")
    symbol: str = Field(..., description="品种")
    volume: float = Field(..., description="手数")
    type: str = Field(..., description="订单类型: buy/sell/buy_limit/sell_limit/buy_stop/sell_stop")
    price: float = Field(0.0, description="价格 (市价=0)")
    sl: float = Field(0.0, description="止损")
    tp: float = Field(0.0, description="止盈")
    comment: str = Field("", description="备注")
    expiration: str = Field("", description="到期时间 ISO8601")


class BatchSendOrdersReq(BaseModel):
    orders: List[BatchSendOrderItem] = Field(..., description="批量下单列表")


def _svc(req: Request) -> AsyncTradeService:
    svc = getattr(req.app.state, "async_trade_service", None)
    if svc is None:
        svc = AsyncTradeService(req.app.state.pool, cache=req.app.state.cache)
        req.app.state.async_trade_service = svc
    return svc


def _batch_resp(r) -> BatchCloseResp:
    inner = getattr(getattr(r, "result", None), "results", []) or []
    results = [MessageToDict(x, preserving_proto_field_name=True,
                             always_print_fields_with_no_presence=True) for x in inner]
    return BatchCloseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, results=results)


@router.post("/positions/batch-close", response_model=BatchCloseResp, summary="批量平仓 (BatchClosePositions)")
def batch_close_positions(body: BatchCloseReq, request: Request, _=Depends(require_auth)):
    groups = defaultdict(list)
    seen = set()
    for item in body.positions:
        if item.position in seen or item.login <= 0 or item.position <= 0:
            return BatchCloseResp(ret_code=ERROR_INVALID_PARAM, ret_msg="无效账号、持仓编号或重复持仓")
        seen.add(item.position)
        groups[item.login, item.volume].append(item.position)
    if not groups:
        return BatchCloseResp(ret_code=ERROR_INVALID_PARAM, ret_msg="positions 列表为空")
    svc = _svc(request)
    results = {}
    for (login, volume), tickets in groups.items():
        req = pb.BatchClosePositionsRequest(login=login, positions=tickets, volume=volume)
        reply = _batch_resp(svc.BatchClosePositions(req, _Ctx()))
        for result in reply.results:
            results[int(result["position"])] = result
        for ticket in tickets:
            results.setdefault(ticket, dict(position=str(ticket), success=False, error=reply.ret_msg))
    ordered = [results[item.position] for item in body.positions]
    succeeded = sum(row["success"] for row in ordered)
    return BatchCloseResp(ret_code=SUCCESS if succeeded else ERROR_GENERIC, time_now=reply.time_now,
                          ret_msg=f"批量平仓完成，成功{succeeded}，失败{len(ordered)-succeeded}", results=ordered)


@router.post("/copy-trade", response_model=BatchCloseResp, summary="跟单交易 (CopyTrade)")
async def copy_trade(body: CopyTradeReq, request: Request, _=Depends(require_auth)):
    return _batch_resp(_svc(request).CopyTrade(_R(**body.model_dump()), _Ctx()))


@router.post("/copy-close", response_model=BatchCloseResp, summary="跟随平仓 (CopyClose)")
async def copy_close(body: CopyCloseReq, request: Request, _=Depends(require_auth)):
    return _batch_resp(_svc(request).CopyClose(_R(**body.model_dump()), _Ctx()))


@router.post("/orders/batch", response_model=BatchCloseResp, summary="批量下单 (BatchSendOrders)")
def batch_send_orders(body: BatchSendOrdersReq, request: Request, _=Depends(require_auth)):
    orders = [pb.SendOrderRequest(**item.model_dump()) for item in body.orders]
    return _batch_resp(_svc(request).BatchSendOrders(pb.BatchSendOrdersRequest(orders=orders), _Ctx()))


@router.delete("/orders/batch", response_model=BatchCloseResp, summary="批量删除挂单 (BatchDeleteOrders)")
async def batch_delete_orders(request: Request, body: BatchDeleteOrdersReq = Body(...), _=Depends(require_auth)):
    return _batch_resp(_svc(request).BatchDeleteOrders(_R(**body.model_dump()), _Ctx()))
