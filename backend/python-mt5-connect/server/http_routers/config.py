from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from services.config_service import ConfigService

router = APIRouter()


def _proto_to_dict(msg) -> Dict[str, Any]:
    if msg is None:
        return {}
    try:
        from google.protobuf.json_format import MessageToDict
        return MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=False)
    except Exception:
        return {}


def _svc(req: Request) -> ConfigService:
    svc = getattr(req.app.state, "config_service", None)
    if svc is None:
        svc = ConfigService(req.app.state.pool,
                            admin_service=getattr(req.app.state, "admin_service", None))
        req.app.state.config_service = svc
    return svc


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class ServerConfigResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class UpdateServerConfigReq(BaseModel):
    config_json: str = Field(..., description="JSON 格式的服务器配置")


class HolidaysResp(BaseResp):
    data: List[Dict[str, Any]] = []


class AddHolidayReq(BaseModel):
    name: str = Field(..., description="假期名称")
    start_date: str = Field(..., description="开始日期, 格式 YYYY-MM-DD")
    end_date: str = Field("", description="结束日期, 格式 YYYY-MM-DD; 省略则单日")
    full_day: bool = Field(True, description="是否全天休市")


class RoutesResp(BaseResp):
    data: List[Dict[str, Any]] = []


class UpdateRouteReq(BaseModel):
    route_name: str = Field(..., description="路由规则名 (GetRoutes 返回的 name 字段)")
    enabled: bool = Field(..., description="启用/禁用该路由")


class FeedersResp(BaseResp):
    data: List[Dict[str, Any]] = []


@router.get("/server-config", response_model=ServerConfigResp, summary="获取服务器配置 (GetServerConfig)")
def get_server_config(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetServerConfig(RpcRequestProxy(), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return ServerConfigResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.put("/server-config", response_model=BaseResp, summary="更新服务器配置 (UpdateServerConfig)")
def update_server_config(body: UpdateServerConfigReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).UpdateServerConfig(RpcRequestProxy(**body.model_dump()), HttpRpcContext())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.get("/holidays", response_model=HolidaysResp, summary="获取假期列表 (GetHolidays)")
def get_holidays(request: Request, year: int = 0, _=Depends(require_auth)):
    r = _svc(request).GetHolidays(RpcRequestProxy(year=year), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "holidays", []) or []
    data = [_proto_to_dict(h) for h in inner]
    return HolidaysResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)


@router.post("/holidays", response_model=BaseResp, summary="添加假期 (AddHoliday)")
def add_holiday(body: AddHolidayReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).AddHoliday(RpcRequestProxy(**body.model_dump()), HttpRpcContext())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.delete("/holidays/{holiday_id}", response_model=BaseResp, summary="删除假期 (DeleteHoliday)")
def delete_holiday(holiday_id: str, request: Request, _=Depends(require_auth)):
    r = _svc(request).DeleteHoliday(RpcRequestProxy(holiday_id=holiday_id), HttpRpcContext())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.get("/routes", response_model=RoutesResp, summary="获取路由配置 (GetRoutes)")
def get_routes(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetRoutes(RpcRequestProxy(), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "routes", []) or []
    data = [_proto_to_dict(rt) for rt in inner]
    return RoutesResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)


@router.put("/routes", response_model=BaseResp, summary="更新路由配置 (UpdateRoute)")
def update_route(body: UpdateRouteReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).UpdateRoute(RpcRequestProxy(**body.model_dump()), HttpRpcContext())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.get("/feeders", response_model=FeedersResp, summary="获取行情馈送源配置 (GetFeeders)")
def get_feeders(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetFeeders(RpcRequestProxy(), HttpRpcContext())
    inner = getattr(getattr(r, "result", None), "feeders", []) or []
    data = [_proto_to_dict(f) for f in inner]
    return FeedersResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)
