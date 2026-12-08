"""MT5 异步批量交易路由 — /api/v1/trade-async/*

路由列表:
  POST   /api/v1/trade-async/positions/batch-close   批量平仓 (BatchClosePositions)
  POST   /api/v1/trade-async/copy-trade              跟单交易 (CopyTrade)
  POST   /api/v1/trade-async/copy-close              跟随平仓 (CopyClose)
  POST   /api/v1/trade-async/orders/batch            批量下单 (BatchSendOrders)
  DELETE /api/v1/trade-async/orders/batch            批量删除挂单 (BatchDeleteOrders)
"""
from typing import Any, Dict, List

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from services.async_trade_service import AsyncTradeService

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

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
    volume: float = Field(0.0, description="平仓手数 (0=全部平仓)")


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


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _svc(req: Request) -> AsyncTradeService:
    svc = getattr(req.app.state, "async_trade_service", None)
    if svc is None:
        svc = AsyncTradeService(req.app.state.pool, cache=req.app.state.cache)
        req.app.state.async_trade_service = svc
    return svc


def _batch_resp(r) -> BatchCloseResp:
    inner = getattr(getattr(r, "result", None), "results", []) or []
    try:
        from google.protobuf.json_format import MessageToDict
        results = [MessageToDict(x, preserving_proto_field_name=True) for x in inner]
    except Exception:
        results = []
    return BatchCloseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, results=results)


@router.post("/positions/batch-close", response_model=BatchCloseResp, summary="批量平仓 (BatchClosePositions)")
async def batch_close_positions(body: BatchCloseReq, request: Request, _=Depends(require_auth)):
    positions = [item.model_dump() for item in body.positions]
    return _batch_resp(_svc(request).BatchClosePositions(_R(positions=positions), _Ctx()))


@router.post("/copy-trade", response_model=BatchCloseResp, summary="跟单交易 (CopyTrade)")
async def copy_trade(body: CopyTradeReq, request: Request, _=Depends(require_auth)):
    return _batch_resp(_svc(request).CopyTrade(_R(**body.model_dump()), _Ctx()))


@router.post("/copy-close", response_model=BatchCloseResp, summary="跟随平仓 (CopyClose)")
async def copy_close(body: CopyCloseReq, request: Request, _=Depends(require_auth)):
    return _batch_resp(_svc(request).CopyClose(_R(**body.model_dump()), _Ctx()))


@router.post("/orders/batch", response_model=BatchCloseResp, summary="批量下单 (BatchSendOrders)")
async def batch_send_orders(body: BatchSendOrdersReq, request: Request, _=Depends(require_auth)):
    orders = [item.model_dump() for item in body.orders]
    return _batch_resp(_svc(request).BatchSendOrders(_R(orders=orders), _Ctx()))


@router.delete("/orders/batch", response_model=BatchCloseResp, summary="批量删除挂单 (BatchDeleteOrders)")
async def batch_delete_orders(request: Request, body: BatchDeleteOrdersReq = Body(...), _=Depends(require_auth)):
    return _batch_resp(_svc(request).BatchDeleteOrders(_R(**body.model_dump()), _Ctx()))
