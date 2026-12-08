"""MT5 报表路由 — /api/v1/reports/*

路由列表:
  GET  /api/v1/reports/account-summary     账户汇总统计 (GetAccountSummary)
  GET  /api/v1/reports/market-summary      市场汇总 (GetMarketSummary)
  GET  /api/v1/reports/currency-summary    货币汇总 (GetCurrencySummary)
  GET  /api/v1/reports/daily-report        日报 (GetDailyReport)
  POST /api/v1/reports/generate            生成自定义报表 (GenerateReport)
  GET  /api/v1/reports/journal-logs        服务器日志 (GetJournalLogs)
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from http_utils import _Ctx, _R, require_auth
from services.reports_service import ReportsService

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


def _svc(req: Request) -> ReportsService:
    # 惰性单例，理由同 query.py：服务无请求态，每请求构造纯属浪费
    svc = getattr(req.app.state, "reports_service", None)
    if svc is None:
        svc = ReportsService(req.app.state.pool)
        req.app.state.reports_service = svc
    return svc


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class SummaryResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class DataListResp(BaseResp):
    data: List[Dict[str, Any]] = []


class GenerateReportReq(BaseModel):
    report_type: str = Field(..., description="报表类型: profit_loss/trading_volume")
    login: int = Field(0, description="账户 login (0=全部)")
    group: str = Field("", description="账户组 (空=全部)")
    from_: int = Field(0, alias="from", description="起始 Unix 时间戳")
    to: int = Field(0, description="结束 Unix 时间戳 (0=当前)")
    format: str = Field("json", description="输出格式: json/csv")

    model_config = {"populate_by_name": True}


class GenerateReportResp(BaseResp):
    data: List[Dict[str, Any]] = []
    total: int = 0


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/account-summary", response_model=SummaryResp, summary="账户汇总统计 (GetAccountSummary)")
async def get_account_summary(
    request: Request,
    group: str = Query("", description="账户组过滤 (空=全部)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetAccountSummary(_R(group=group), _Ctx())
    result = _proto_to_dict(getattr(r, "summary", None)) if r.ret_code == 0 else None
    return SummaryResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), result=result)


@router.get("/market-summary", response_model=SummaryResp, summary="市场汇总 (GetMarketSummary)")
async def get_market_summary(
    request: Request,
    group: str = Query("", description="账户组过滤 (空=全部)"),
    symbol: str = Query("", description="品种过滤 (空=全部)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetMarketSummary(_R(group=group, symbol=symbol), _Ctx())
    result = _proto_to_dict(getattr(r, "summary", None)) if r.ret_code == 0 else None
    return SummaryResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), result=result)


@router.get("/currency-summary", response_model=DataListResp, summary="货币汇总 (GetCurrencySummary)")
async def get_currency_summary(
    request: Request,
    group: str = Query("", description="账户组过滤 (空=全部)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetCurrencySummary(_R(group=group), _Ctx())
    inner = getattr(getattr(r, "result", None), "stats", []) or []
    data = [_proto_to_dict(s) for s in inner]
    return DataListResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)


@router.get("/daily-report", response_model=SummaryResp, summary="日报 (GetDailyReport)")
async def get_daily_report(
    request: Request,
    date: str = Query("", description="日期 YYYY-MM-DD (空=今天)"),
    group: str = Query("", description="账户组过滤 (空=全部)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetDailyReport(_R(date=date, group=group), _Ctx())
    result = _proto_to_dict(getattr(r, "report", None)) if r.ret_code == 0 else None
    return SummaryResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), result=result)


@router.post("/generate", response_model=GenerateReportResp, summary="生成自定义报表 (GenerateReport)")
async def generate_report(body: GenerateReportReq, request: Request, _=Depends(require_auth)):
    r = _svc(request).GenerateReport(_R(**body.model_dump(by_alias=True)), _Ctx())
    inner = getattr(getattr(r, "result", None), "data", []) or []
    data = [_proto_to_dict(item) for item in inner]
    total = getattr(getattr(r, "result", None), "total", len(data)) or len(data)
    return GenerateReportResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data, total=total)


@router.get("/journal-logs", response_model=DataListResp, summary="服务器日志 (GetJournalLogs)")
async def get_journal_logs(
    request: Request,
    from_time: int = Query(0, description="起始 Unix 时间戳"),
    to_time: int = Query(0, description="结束 Unix 时间戳 (0=当前)"),
    level: int = Query(0, description="日志级别 (0=全部)"),
    count: int = Query(100, description="最多条数 (最大 1000)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetJournalLogs(_R(**{"from": from_time}, to=to_time, level=level, count=count), _Ctx())
    inner = getattr(getattr(r, "result", None), "logs", []) or []
    data = [_proto_to_dict(log) for log in inner]
    return DataListResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=getattr(r, "time_now", 0), data=data)
