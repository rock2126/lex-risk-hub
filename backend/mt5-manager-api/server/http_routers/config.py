"""MT5 配置路由 — /api/v1/config/*

路由列表:
  GET  /api/v1/config/server-config          获取服务器配置 (GetServerConfig)
  PUT  /api/v1/config/server-config          更新服务器配置 (UpdateServerConfig)
  GET  /api/v1/config/holidays               获取假期列表 (GetHolidays)
  POST /api/v1/config/holidays               添加假期 (AddHoliday)
  DELETE /api/v1/config/holidays/{id}        删除假期 (DeleteHoliday)
  GET  /api/v1/config/routes                 获取路由配置 (GetRoutes)
  PUT  /api/v1/config/routes                 更新路由配置 (UpdateRoute)
  GET  /api/v1/config/data-sources           获取数据源配置 (GetDataSources)
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from services.config_service import ConfigService

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _proto_to_dict(msg) -> Dict[str, Any]:
    if msg is None:
        return {}
    try:
        from google.protobuf.json_format import MessageToDict
        return MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=False)
    except Exception:
        return {}


def _svc(req: Request) -> ConfigService:
    # 惰性单例，理由同 query.py：服务无请求态，每请求构造纯属浪费
    svc = getattr(req.app.state, "config_service", None)
    if svc is None:
        svc = ConfigService(req.app.state.pool,
                            admin_service=getattr(req.app.state, "admin_service", None))
        req.app.state.config_service = svc
    return svc


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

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
    route_id: str = Field(..., description="路由规则名 (GetRoutes 返回的 symbol 字段)")
    enabled: bool = Field(..., description="启用/禁用该路由")
    symbol: str = Field("", description="暂不支持修改, 传入将被拒绝")
    gateway: str = Field("", description="暂不支持修改, 传入将被拒绝")


class DataSourcesResp(BaseResp):
    data: List[Dict[str, Any]] = []


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/server-config", response_model=ServerConfigResp, summary="获取服务器配置 (GetServerConfig)")
async def get_server_config(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetServerConfig(_R(), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return ServerConfigResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.put("/server-config", response_model=BaseResp, summary="更新服务器配置 (UpdateServerConfig)")
async def update_server_config(body: UpdateServerConfigReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).UpdateServerConfig(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.get("/holidays", response_model=HolidaysResp, summary="获取假期列表 (GetHolidays)")
async def get_holidays(request: Request, year: int = 0, _=Depends(require_auth)):
    r = _svc(request).GetHolidays(_R(year=year), _Ctx())
    inner = getattr(getattr(r, "result", None), "holidays", []) or []
    data = [_proto_to_dict(h) for h in inner]
    return HolidaysResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)


@router.post("/holidays", response_model=BaseResp, summary="添加假期 (AddHoliday)")
async def add_holiday(body: AddHolidayReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).AddHoliday(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.delete("/holidays/{holiday_id}", response_model=BaseResp, summary="删除假期 (DeleteHoliday)")
async def delete_holiday(holiday_id: str, request: Request, _=Depends(require_auth)):
    r = _svc(request).DeleteHoliday(_R(holiday_id=holiday_id), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.get("/routes", response_model=RoutesResp, summary="获取路由配置 (GetRoutes)")
async def get_routes(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetRoutes(_R(), _Ctx())
    inner = getattr(getattr(r, "result", None), "routes", []) or []
    data = [_proto_to_dict(rt) for rt in inner]
    return RoutesResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)


@router.put("/routes", response_model=BaseResp, summary="更新路由配置 (UpdateRoute)")
async def update_route(body: UpdateRouteReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).UpdateRoute(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0))


@router.get("/data-sources", response_model=DataSourcesResp, summary="获取数据源配置 (GetDataSources)")
async def get_data_sources(request: Request, _=Depends(require_auth)):
    r = _svc(request).GetDataSources(_R(), _Ctx())
    inner = getattr(r, "data_sources", []) or []
    data = [_proto_to_dict(ds) for ds in inner]
    return DataSourcesResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)
