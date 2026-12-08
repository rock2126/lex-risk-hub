"""MT5 管理路由 — /api/v1/admin/*

路由列表:
  POST  /api/v1/admin/users               创建账户 (AddUser)
  PUT   /api/v1/admin/users/{login}       更新账户 (UpdateUser)
  POST  /api/v1/admin/symbols             创建/更新品种 (CreateOrUpdateSymbol)
  DELETE /api/v1/admin/symbols/{symbol}  删除品种 (DeleteSymbol)
  GET   /api/v1/admin/spread-config       获取品种点差配置 (GetSpreadConfig)
  PUT   /api/v1/admin/spread              更新品种点差 (UpdateSpread)
"""
from typing import Any, Dict, Optional

import pb2
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from services.admin_service import AdminService

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class AddUserReq(BaseModel):
    login: int = Field(..., description="账户 login (必须 >0, MT5 不支持自动分配)")
    group: str = Field(..., description="账户组 (必填)")
    leverage: int = Field(..., description="杠杆 (必填, 如 100)")
    master_password: str = Field(..., description="主密码")
    investor_password: str = Field(..., description="只读密码")
    name: str = Field("", description="显示名称 (若未填 first_name/last_name 则使用此字段)")
    first_name: str = Field("", description="名")
    last_name: str = Field("", description="姓")
    middle_name: str = Field("", description="中间名")
    email: str = Field("", description="邮箱")
    phone: str = Field("", description="电话")
    company: str = Field("", description="公司")
    city: str = Field("", description="城市")
    comment: str = Field("", description="备注")
    phone_password: str = Field("", description="电话密码")
    status: str = Field("", description="账户状态")
    agent: int = Field(0, description="代理 login")
    limit_orders: int = Field(0, description="最大挂单数 (0=组默认)")


class UpdateUserReq(BaseModel):
    group: str = Field("", description="新分组 (空=不修改)")
    leverage: int = Field(0, description="新杠杆 (0=不修改)")
    first_name: str = Field("", description="名 (空=不修改)")
    last_name: str = Field("", description="姓 (空=不修改)")
    middle_name: str = Field("", description="中间名 (空=不修改)")
    email: str = Field("", description="邮箱 (空=不修改)")
    phone: str = Field("", description="电话 (空=不修改)")
    company: str = Field("", description="公司 (空=不修改)")
    city: str = Field("", description="城市 (空=不修改)")
    comment: str = Field("", description="备注 (空=不修改)")
    rights: int = Field(0, description="权限位 (0=不修改)")
    master_password: str = Field("", description="新主密码 (空=不修改)")
    investor_password: str = Field("", description="新只读密码 (空=不修改)")


class SymbolReq(BaseModel):
    symbol: str = Field(..., description="品种名称, 如 EURUSD")
    description: str = Field("", description="品种描述")
    path: str = Field("", description="品种路径, 如 Forex\\Majors")
    digits: int = Field(5, description="价格精度")
    contract_size: float = Field(100000.0, description="合约大小")
    volume_min: float = Field(0.01, description="最小手数")
    volume_max: float = Field(500.0, description="最大手数")
    volume_step: float = Field(0.01, description="手数步长")
    trade_mode: int = Field(0, description="交易模式 (0=完整)")
    currency_base: str = Field("", description="基础货币, 如 EUR")
    currency_profit: str = Field("", description="盈利货币, 如 USD")
    currency_margin: str = Field("", description="保证金货币")
    margin_initial: float = Field(0.0, description="初始保证金")
    margin_maintenance: float = Field(0.0, description="维持保证金")
    spread: int = Field(0, description="固定点差 (0=浮动)")
    stops_level: int = Field(0, description="止损冻结距离 (点)")
    freeze_level: int = Field(0, description="冻结距离 (点)")


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class AddUserResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class SpreadConfigResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _svc(req: Request) -> AdminService:
    return req.app.state.admin_service


@router.post("/users", response_model=AddUserResp, summary="创建账户 (AddUser)")
async def add_user(body: AddUserReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).AddUser(_R(**body.model_dump()), _Ctx())
    result = None
    if r.ret_code == 0:
        try:
            from google.protobuf.json_format import MessageToDict
            result = MessageToDict(r.result, preserving_proto_field_name=True) if r.result else None
        except Exception:
            result = {}
    return AddUserResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.put("/users/{login}", response_model=BaseResp, summary="更新账户 (UpdateUser)")
async def update_user(login: int, body: UpdateUserReq, request: Request, _=Depends(require_auth)):
    data = body.model_dump()
    data["login"] = login
    r = _svc(request).UpdateUser(_R(**data), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.post("/symbols", response_model=BaseResp, summary="创建/更新品种 (CreateOrUpdateSymbol)")
async def create_or_update_symbol(body: SymbolReq, request: Request, _=Depends(require_auth)):
    symbol = pb2.MTConSymbol(**body.model_dump())
    r = _svc(request).CreateOrUpdateSymbol(pb2.CreateOrUpdateSymbolRequest(symbol=symbol), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.delete("/symbols/{symbol}", response_model=BaseResp, summary="删除品种 (DeleteSymbol)")
async def delete_symbol(symbol: str, request: Request, _=Depends(require_auth)):
    r = _svc(request).DeleteSymbol(_R(symbol=symbol), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


class UpdateSpreadReq(BaseModel):
    symbol: str = Field(..., description="品种名称, 如 EURUSD")
    spread: int = Field(..., description="新点差值 (单位: 点)")


@router.get("/spread-config", response_model=SpreadConfigResp, summary="获取品种点差配置 (GetSpreadConfig)")
async def get_spread_config(
    request: Request,
    symbol: str = Query(..., description="品种名称, 如 EURUSD"),
    _=Depends(require_auth),
):
    r = _svc(request).GetSpreadConfig(_R(symbol=symbol), _Ctx())
    try:
        from google.protobuf.json_format import MessageToDict
        result = MessageToDict(r.result, preserving_proto_field_name=True) if r.ret_code == 0 and r.result else None
    except Exception:
        result = None
    return SpreadConfigResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.put("/spread", response_model=BaseResp, summary="更新品种点差 (UpdateSpread)")
async def update_spread(body: UpdateSpreadReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).UpdateSpread(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)
