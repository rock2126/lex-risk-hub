"""MT5 查询路由 — /api/v1/query/*

路由列表:
  GET  /api/v1/query/users/{login}             用户信息 (GetUser)
  GET  /api/v1/query/users                     按组查询用户 (GetUsersFromGroup)
  GET  /api/v1/query/users/total               用户总数 (GetUsersTotal)
  GET  /api/v1/query/accounts/{login}          账户资金信息 (GetAccount)
  GET  /api/v1/query/accounts                  所有账户 (GetAllAccounts)
  GET  /api/v1/query/positions/{login}         账户持仓 (GetPositions)
  GET  /api/v1/query/deals/{login}             交易历史 (GetDeals)
  GET  /api/v1/query/orders/{login}            所有挂单 (GetAllOrders)
  GET  /api/v1/query/orders/single/{order_id}  单订单详情 (GetOrder)
  GET  /api/v1/query/orders/history            按 ticket 查询历史订单 (GetHistoryOrdersByTickets)
  GET  /api/v1/query/symbols                   所有品种 (GetAllSymbols)
  GET  /api/v1/query/symbols/{symbol}          单品种信息 (GetSymbol)
  GET  /api/v1/query/groups                    所有账户组 (GetAllGroups)
  GET  /api/v1/query/requests                  所有 Dealer 请求 (GetAllRequests)
  GET  /api/v1/query/requests/total            请求总数 (TotalRequest)
  GET  /api/v1/query/requests/{request_id}     单请求详情 (GetRequest)
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from http_utils import _Ctx, _R, require_auth
from services.query_service import QueryService

router = APIRouter()
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------

def _proto_to_dict(msg) -> Dict[str, Any]:
    if msg is None:
        return {}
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


class RequestsResp(BaseResp):
    data: List[Dict[str, Any]] = []


class RequestResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/source-snapshot", response_model=SourceSnapshotResp, summary="风控批量实时快照")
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
        result = read_source_snapshot(request.app.state.pool, group, from_time, to_time)
        return SourceSnapshotResp(ret_code=0, ret_msg="Snapshot retrieved",
                                  time_now=get_current_timestamp(), result=result)
    except Exception as error:
        logger.error("Source snapshot failed (%s)", type(error).__name__, exc_info=True)
        return SourceSnapshotResp(ret_code=9 if isinstance(error, TimeoutError) else 2,
                                  ret_msg="Source snapshot unavailable",
                                  time_now=get_current_timestamp())

def _svc(req: Request) -> QueryService:
    # 惰性单例：服务对请求无状态（池/缓存注入），每请求 new 一个会带来
    # 每请求 2 行 init 日志 + 池统计锁争抢 + 对象churn（压测实测日志刷屏）
    svc = getattr(req.app.state, "query_service", None)
    if svc is None:
        svc = QueryService(req.app.state.pool, req.app.state.cache)
        req.app.state.query_service = svc
    return svc


@router.get("/users/total", response_model=TotalResp, summary="用户总数 (GetUsersTotal)")
async def get_users_total(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetUsersTotal(_R(), _Ctx())
    total = getattr(getattr(r, "result", None), "total", 0) or 0
    return TotalResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, total=total)


@router.get("/users/{login}", response_model=UserResp, summary="用户信息 (GetUser)")
async def get_user(login: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetUser(_R(login=login), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return UserResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/users", response_model=UsersResp, summary="按组查询用户 (GetUsersFromGroup)")
async def get_users_from_group(
    request: Request,
    group: str = Query("", description="组名 (空=获取所有组用户)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetUsersFromGroup(_R(group=group), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(u) for u in inner]
    return UsersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/accounts/{login}", response_model=AccountResp, summary="账户资金信息 (GetAccount)")
async def get_account(
    login: int,
    request: Request,
    force_request: bool = Query(False, description="强制跳过缓存直接查询 MT5"),
    _=Depends(require_auth),
):
    r = _svc(request).GetAccount(_R(login=login, force_request=force_request), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return AccountResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/accounts", response_model=AccountsResp, summary="所有账户资金信息 (GetAllAccounts)")
async def get_all_accounts(
    request: Request,
    group: str = Query("", description="组名过滤"),
    filter: str = Query("", description="筛选类型 (空=全部, MarginCall=爆仓预警)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetAllAccounts(_R(group=group, filter=filter), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(a) for a in inner]
    return AccountsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/positions/{login}", response_model=PositionsResp, summary="账户持仓 (GetPositions)")
async def get_positions(login: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetPositions(_R(login=login), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(p) for p in inner]
    return PositionsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/deals/{login}", response_model=DealsResp, summary="交易历史 (GetDeals)")
async def get_deals(
    login: int,
    request: Request,
    from_time: int = Query(0, description="起始 Unix 时间戳"),
    to_time: int = Query(0, description="结束 Unix 时间戳 (0=当前)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetDeals(_R(login=login, **{"from": from_time}, to=to_time), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(d) for d in inner]
    return DealsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/orders/single/{order_id}", response_model=OrderResp, summary="单订单详情 (GetOrder)")
async def get_order(order_id: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetOrder(_R(order_id=order_id), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return OrderResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/orders/history", response_model=OrdersResp, summary="按 ticket 查询历史订单 (GetHistoryOrdersByTickets)")
async def get_history_orders_by_tickets(
    request: Request,
    tickets: str = Query(..., description="逗号分隔的 ticket 列表, 如 123,456,789"),
    login: int = Query(0, description="账户 login (可选)"),
    _=Depends(require_auth),
):
    ticket_list = [int(t.strip()) for t in tickets.split(",") if t.strip()]
    r = _svc(request).GetHistoryOrdersByTickets(_R(tickets=ticket_list, login=login), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(o) for o in inner]
    return OrdersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/orders/{login}", response_model=OrdersResp, summary="所有挂单 (GetAllOrders)")
async def get_all_orders(
    login: int,
    request: Request,
    order_type: str = Query("Opened", description="订单类型: Opened / PendingOnly / History"),
    group: str = Query("", description="账户所在组"),
    _=Depends(require_auth),
):
    r = _svc(request).GetAllOrders(_R(login=login, type=order_type, group=group, to=0), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(o) for o in inner]
    return OrdersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/symbols", response_model=SymbolsResp, summary="所有品种 (GetAllSymbols)")
async def get_all_symbols(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetAllSymbols(_R(), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(s) for s in inner]
    return SymbolsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/symbols/{symbol}", response_model=SymbolResp, summary="单品种信息 (GetSymbol)")
async def get_symbol(symbol: str, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetSymbol(_R(name=symbol), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return SymbolResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/groups", response_model=GroupsResp, summary="所有账户组 (GetAllGroups)")
async def get_all_groups(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetAllGroups(_R(), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(g) for g in inner]
    return GroupsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/requests/total", response_model=TotalResp, summary="Dealer 请求总数 (TotalRequest)")
async def total_request(request: Request, _=Depends(require_auth)):
    r = _svc(request).TotalRequest(_R(), _Ctx())
    total = getattr(getattr(r, "result", None), "total", 0) or 0
    return TotalResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, total=total)


@router.get("/requests", response_model=RequestsResp, summary="所有 Dealer 请求 (GetAllRequests)")
async def get_all_requests(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetAllRequests(_R(), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(req) for req in inner]
    return RequestsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/requests/{request_id}", response_model=RequestResp, summary="单请求详情 (GetRequest)")
async def get_request(request_id: int, request: Request, _=Depends(require_auth)):
    r = _svc(request).GetRequest(_R(id=request_id), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return RequestResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)
