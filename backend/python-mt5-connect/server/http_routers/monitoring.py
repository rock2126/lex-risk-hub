from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from services.monitoring_service import MonitoringService

router = APIRouter()


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class OnlineUsersResp(BaseResp):
    data: List[Dict[str, Any]] = []
    total: int = 0


class HealthResp(BaseResp):
    healthy: bool = False
    details: Dict[str, Any] = {}


class ServerTimeResp(BaseResp):
    server_time: int = 0


class ServerInfoResult(BaseModel):
    server_name: str | None = None
    server_address: str | None = None


class ServerInfoResp(BaseResp):
    result: ServerInfoResult | None = None


class ConnectionPoolStatsResp(BaseResp):
    stats: Dict[str, Any] = {}


class SystemMetricsResp(BaseResp):
    result: Dict[str, Any] = {}


class SubscriberStatsResp(BaseResp):
    result: Dict[str, Any] = {}


def _proto_to_dict(msg) -> Dict[str, Any]:
    if msg is None:
        return {}
    try:
        from google.protobuf.json_format import MessageToDict
        return MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)
    except Exception:
        return {}


def _svc(req: Request) -> MonitoringService:
    svc = getattr(req.app.state, "monitoring_service", None)
    if svc is None:
        svc = MonitoringService(req.app.state.pool)
        req.app.state.monitoring_service = svc
    return svc


@router.get("/online-users", response_model=OnlineUsersResp, summary="在线用户 (GetOnlineUsers)")
def get_online_users(
    request: Request,
    group: str = Query("", description="账户组过滤 (空=全部)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetOnlineUsers(RpcRequestProxy(group=group), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "users", []) or []
    data = [_proto_to_dict(u) for u in inner]
    total = len(data)
    return OnlineUsersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data, total=total)


@router.get("/health", response_model=HealthResp, summary="服务健康检查 (HealthCheck)")
def health_check(request: Request, _=Depends(require_auth)):
    r = _svc(request).HealthCheck(RpcRequestProxy(), HttpRpcContext())
    healthy = r.ret_code == 0
    details = _proto_to_dict(getattr(r, "result", None))
    return HealthResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, healthy=healthy, details=details)


@router.get("/server-time", response_model=ServerTimeResp, summary="获取服务器时间 (GetServerTime)")
def get_server_time(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetServerTime(RpcRequestProxy(), HttpRpcContext())
    server_time = getattr(getattr(r, "result", None), "server_time", 0) or 0
    return ServerTimeResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, server_time=server_time)


@router.get("/connection-pool-stats", response_model=ConnectionPoolStatsResp, summary="连接池统计 (GetConnectionPoolStats)")
def get_connection_pool_stats(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetConnectionPoolStats(RpcRequestProxy(), HttpRpcContext())
    stats = _proto_to_dict(getattr(r, "result", None))
    return ConnectionPoolStatsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, stats=stats)


@router.get("/server-info", response_model=ServerInfoResp, summary="获取服务器名称和地址 (GetServerInfo)")
def get_server_info(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetServerInfo(RpcRequestProxy(), HttpRpcContext())
    result = None
    if r.ret_code == 0:
        result = ServerInfoResult(
            server_name=r.result.server_name if r.result.HasField("server_name") else None,
            server_address=r.result.server_address if r.result.HasField("server_address") else None,
        )
    return ServerInfoResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/system-metrics", response_model=SystemMetricsResp, summary="系统指标 (GetSystemMetrics)")
def get_system_metrics(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetSystemMetrics(RpcRequestProxy(), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None))
    return SystemMetricsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/subscriber-stats", response_model=SubscriberStatsResp, summary="订阅者统计 (GetSubscriberStats)")
def get_subscriber_stats(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetSubscriberStats(RpcRequestProxy(), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None))
    return SubscriberStatsResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)
