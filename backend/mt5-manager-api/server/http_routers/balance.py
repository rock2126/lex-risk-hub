"""MT5 资金操作路由 — /api/v1/balance/*

路由列表:
  POST   /api/v1/balance/deposit                   入金 (Deposit)
  POST   /api/v1/balance/withdraw                  出金 (Withdraw)
  POST   /api/v1/balance/credit-deposit            信用增加 (CreditDeposit)
  POST   /api/v1/balance/credit-withdraw           信用减少 (CreditWithdraw)
"""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from services.balance_service import BalanceService

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class FundReq(BaseModel):
    login: int = Field(..., description="账户 login")
    amount: float = Field(..., description="金额 (正数)")
    comment: str = Field("", description="备注 (建议填写唯一值实现幂等)")
    enable_trading: bool = Field(False, description="入金后自动开启交易权限 (仅 Deposit 有效)")


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _svc(req: Request) -> BalanceService:
    svc = getattr(req.app.state, "balance_service", None)
    if svc is None:
        svc = BalanceService(req.app.state.pool, req.app.state.cache)
        req.app.state.balance_service = svc
    return svc


@router.post("/deposit", response_model=BaseResp, summary="入金 (Deposit)")
async def deposit(body: FundReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).Deposit(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.post("/withdraw", response_model=BaseResp, summary="出金 (Withdraw)")
async def withdraw(body: FundReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).Withdraw(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.post("/credit-deposit", response_model=BaseResp, summary="信用增加 (CreditDeposit)")
async def credit_deposit(body: FundReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).CreditDeposit(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)


@router.post("/credit-withdraw", response_model=BaseResp, summary="信用减少 (CreditWithdraw)")
async def credit_withdraw(body: FundReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).CreditWithdraw(_R(**body.model_dump()), _Ctx())
    return BaseResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now)
