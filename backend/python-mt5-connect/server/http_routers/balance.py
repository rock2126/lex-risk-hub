from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from services.balance_service import BalanceService

router = APIRouter()


class BalanceAmountReq(BaseModel):
    login: int = Field(..., description="账户 login")
    amount: float = Field(..., description="金额 (正数)")
    comment: str = Field("", description="备注 (建议填写唯一值实现幂等)")


class DepositReq(BalanceAmountReq):
    enable_trading: bool = Field(False, description="入金后自动开启交易权限")


class BalanceOperationResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0
    login: int = 0
    deal_ticket: int = 0


def _svc(req: Request) -> BalanceService:
    svc = getattr(req.app.state, "balance_service", None)
    if svc is None:
        svc = BalanceService(req.app.state.pool, req.app.state.cache)
        req.app.state.balance_service = svc
    return svc


def _to_resp(r) -> BalanceOperationResp:
    result = getattr(r, "result", None)
    return BalanceOperationResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        login=getattr(result, "login", 0) or 0,
        deal_ticket=getattr(result, "deal_ticket", 0) or 0,
    )


@router.post("/deposit", response_model=BalanceOperationResp, summary="入金 (Deposit)")
def deposit(body: DepositReq, request: Request, _=Depends(require_auth)):
    return _to_resp(_svc(request).Deposit(RpcRequestProxy(**body.model_dump()), HttpRpcContext()))


@router.post("/withdraw", response_model=BalanceOperationResp, summary="出金 (Withdraw)")
def withdraw(body: BalanceAmountReq, request: Request, _=Depends(require_auth)):
    return _to_resp(_svc(request).Withdraw(RpcRequestProxy(**body.model_dump()), HttpRpcContext()))


@router.post("/credit-deposit", response_model=BalanceOperationResp, summary="信用增加 (CreditDeposit)")
def credit_deposit(body: BalanceAmountReq, request: Request, _=Depends(require_auth)):
    return _to_resp(_svc(request).CreditDeposit(RpcRequestProxy(**body.model_dump()), HttpRpcContext()))


@router.post("/credit-withdraw", response_model=BalanceOperationResp, summary="信用减少 (CreditWithdraw)")
def credit_withdraw(body: BalanceAmountReq, request: Request, _=Depends(require_auth)):
    return _to_resp(_svc(request).CreditWithdraw(RpcRequestProxy(**body.model_dump()), HttpRpcContext()))
