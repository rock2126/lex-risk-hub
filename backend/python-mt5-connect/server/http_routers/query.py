import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import pb2 as pb
from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from mt5_utils import (
    account_pb_to_dict,
    deal_pb_to_dict,
    order_pb_to_dict,
    position_pb_to_dict,
    symbol_pb_to_dict,
    user_pb_to_dict,
)
from services.query_service import QueryService

router = APIRouter()
logger = logging.getLogger(__name__)

_FAST_PB_CONVERTERS = {
    pb.MTAccount: account_pb_to_dict,
    pb.MTUser: user_pb_to_dict,
    pb.MTPosition: position_pb_to_dict,
    pb.MTOrder: order_pb_to_dict,
    pb.MTDeal: deal_pb_to_dict,
    pb.MTConSymbol: symbol_pb_to_dict,
}


def _proto_to_dict(msg) -> Dict[str, Any]:
    if msg is None:
        return {}
    conv = _FAST_PB_CONVERTERS.get(type(msg))
    if conv is not None:
        return conv(msg)
    try:
        from google.protobuf.json_format import MessageToDict
        return MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=False)
    except Exception:
        try:
            return {f: getattr(msg, f) for f in msg.DESCRIPTOR.fields_by_name}
        except Exception:
            return {}


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class UserResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class UsersResp(BaseResp):
    data: List[Dict[str, Any]] = []


class TotalResp(BaseResp):
    total: int = 0


class AccountResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class AccountsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class PositionsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class DealsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class OrdersResp(BaseResp):
    data: List[Dict[str, Any]] = []


class OrderResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class SymbolsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class SymbolResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class SourceSnapshotResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class GroupsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class DealerRequestsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class DealerRequestResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


@router.get("/source-snapshot", summary="风控批量实时快照")
def get_source_snapshot(
    request: Request,
    group: str = Query("*", min_length=1, max_length=128),
    from_time: int = Query(0, ge=0),
    to_time: int = Query(0, ge=0),
    _=Depends(require_auth),
):
    from mt5_utils import get_current_timestamp
    from source_snapshot import read_source_snapshot

    try:
        pumping = getattr(request.app.state, "pumping", None)
        result = read_source_snapshot(request.app.state.pool, group, from_time, to_time, pumping=pumping)
        return JSONResponse({
            "ret_code": 0,
            "ret_msg": "Snapshot retrieved",
            "time_now": get_current_timestamp(),
            "result": result,
        })
    except Exception as error:
        logger.error("Source snapshot failed (%s)", type(error).__name__, exc_info=True)
        return JSONResponse({
            "ret_code": 9 if isinstance(error, TimeoutError) else 2,
            "ret_msg": "Source snapshot unavailable",
            "time_now": get_current_timestamp(),
            "result": None,
        })


def _svc(req: Request) -> QueryService:
    svc = getattr(req.app.state, "query_service", None)
    if svc is None:
        svc = QueryService(req.app.state.pool, req.app.state.cache)
        req.app.state.query_service = svc
    return svc


@router.get("/users/total", response_model=TotalResp, summary="用户总数 (GetUsersTotal)")
def get_users_total(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetUsersTotal(RpcRequestProxy(), HttpRpcContext())
    total = getattr(getattr(r, "result", None), "total", 0) or 0
    return TotalResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, total=total)


@router.get("/users/{login}", response_model=UserResp, summary="用户信息 (GetUser)")
def get_user(login: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetUser(RpcRequestProxy(login=login), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return UserResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/users", summary="按组查询用户 (GetUsersByGroup)")
def get_users_by_group(
    request: Request,
    group: str = Query("", description="组名 (空=获取所有组用户)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetUsersByGroup(RpcRequestProxy(group=group), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [user_pb_to_dict(u) for u in inner]
    return JSONResponse({"ret_code": r.ret_code, "ret_msg": r.ret_msg, "time_now": r.time_now, "data": data})


@router.get("/accounts/{login}", response_model=AccountResp, summary="账户资金信息 (GetAccount)")
def get_account(
    login: int,
    request: Request,
    force_refresh: bool = Query(False, description="强制跳过缓存直接查询 MT5"),
    _=Depends(require_auth),
):
    r = _svc(request).GetAccount(RpcRequestProxy(login=login, force_refresh=force_refresh), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return AccountResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/accounts", summary="账户资金列表 (GetAccounts)")
def get_accounts(
    request: Request,
    group: str = Query("", description="组名过滤"),
    filter: str = Query("", description="筛选类型 (空=全部, MarginCall=爆仓预警)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetAccounts(RpcRequestProxy(group=group, filter=filter), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [account_pb_to_dict(a) for a in inner]
    return JSONResponse({"ret_code": r.ret_code, "ret_msg": r.ret_msg, "time_now": r.time_now, "data": data})


@router.get("/positions/{login}", response_model=PositionsResp, summary="账户持仓 (GetPositions)")
def get_positions(
    login: int,
    request: Request,
    force_refresh: bool = Query(False, description="强制跳过缓存直接查询 MT5"),
    _=Depends(require_auth),
):
    r = _svc(request).GetPositions(RpcRequestProxy(login=login, force_refresh=force_refresh), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(p) for p in inner]
    return PositionsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/open-orders/{login}", response_model=OrdersResp, summary="账户活跃挂单 (GetOpenOrders)")
def get_open_orders(
    login: int,
    request: Request,
    force_refresh: bool = Query(False, description="强制跳过缓存直接查询 MT5"),
    _=Depends(require_auth),
):
    r = _svc(request).GetOpenOrders(RpcRequestProxy(login=login, force_refresh=force_refresh), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(o) for o in inner]
    return OrdersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/orders/{order_ticket}", response_model=OrderResp, summary="单订单详情 (GetOrder)")
def get_order(order_ticket: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetOrder(RpcRequestProxy(order_ticket=order_ticket), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return OrderResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/history-orders/{login}", response_model=OrdersResp, summary="历史订单查询 (GetHistoryOrders)")
def get_history_orders(
    login: int,
    request: Request,
    from_time: int = Query(0, description="起始 Unix 时间戳"),
    to_time: int = Query(0, description="结束 Unix 时间戳 (0=当前)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetHistoryOrders(
        RpcRequestProxy(login=login, from_time=from_time, to_time=to_time),
        HttpRpcContext(),
    )
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(o) for o in inner]
    return OrdersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/history-orders", response_model=OrdersResp, summary="按 ticket 查询历史订单 (GetHistoryOrdersByTickets)")
def get_history_orders_by_tickets(
    request: Request,
    order_tickets: str = Query(..., description="逗号分隔的 order_ticket 列表, 如 123,456,789"),
    _=Depends(require_auth),
):
    ticket_list = [int(t.strip()) for t in order_tickets.split(",") if t.strip()]
    r = _svc(request).GetHistoryOrdersByTickets(RpcRequestProxy(order_tickets=ticket_list), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(o) for o in inner]
    return OrdersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/deals/{login}", response_model=DealsResp, summary="成交历史 (GetDeals)")
def get_deals(
    login: int,
    request: Request,
    from_time: int = Query(0, description="起始 Unix 时间戳"),
    to_time: int = Query(0, description="结束 Unix 时间戳 (0=当前)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetDeals(RpcRequestProxy(login=login, from_time=from_time, to_time=to_time), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(d) for d in inner]
    return DealsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/symbols", summary="所有品种 (GetAllSymbols)")
def get_all_symbols(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetAllSymbols(RpcRequestProxy(), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [symbol_pb_to_dict(s) for s in inner]
    return JSONResponse({"ret_code": r.ret_code, "ret_msg": r.ret_msg, "time_now": r.time_now, "data": data})


@router.get("/symbols/{symbol}", response_model=SymbolResp, summary="单品种信息 (GetSymbol)")
def get_symbol(symbol: str, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetSymbol(RpcRequestProxy(symbol=symbol), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return SymbolResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/groups", response_model=GroupsResp, summary="所有账户组 (GetAllGroups)")
def get_all_groups(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetAllGroups(RpcRequestProxy(), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(g) for g in inner]
    return GroupsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/dealer-requests/total", response_model=TotalResp, summary="Dealer 请求总数 (GetDealerRequestsTotal)")
def get_dealer_requests_total(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetDealerRequestsTotal(RpcRequestProxy(), HttpRpcContext())
    total = getattr(getattr(r, "result", None), "total", 0) or 0
    return TotalResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, total=total)


@router.get("/dealer-requests", response_model=DealerRequestsResp, summary="所有 Dealer 请求 (GetDealerRequests)")
def get_dealer_requests(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetDealerRequests(RpcRequestProxy(), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(req) for req in inner]
    return DealerRequestsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/dealer-requests/{request_id}", response_model=DealerRequestResp, summary="单 Dealer 请求详情 (GetDealerRequest)")
def get_dealer_request(request_id: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetDealerRequest(RpcRequestProxy(request_id=request_id), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return DealerRequestResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)
