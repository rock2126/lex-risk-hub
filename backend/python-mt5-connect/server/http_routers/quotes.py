"""MT5 行情路由 — /api/v1/quotes/*

路由列表:
  GET /api/v1/quotes/klines             K线数据 (GetKlines)
  GET /api/v1/quotes/klines/history     历史K线 (GetHistoryKlines)
  GET /api/v1/quotes/ticks              Tick数据 (GetTicks)
  GET /api/v1/quotes/latest             最新报价 (GetLatestQuote)
  GET /api/v1/quotes/latest-batch       批量最新报价 (GetLatestQuotes)
  GET /api/v1/quotes/tick-stat          Tick 统计 (GetTickStat)
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from http_utils import _Ctx, _R, require_auth
from services.quotes_service import QuotesService

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class KlineItem(BaseModel):
    time: int = 0
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    close: float = 0.0
    volume: int = 0


class KlinesResp(BaseResp):
    symbol: str = ""
    period: str = ""
    bars: List[Dict[str, Any]] = []


class TicksResp(BaseResp):
    symbol: str = ""
    ticks: List[Dict[str, Any]] = []


class QuoteResp(BaseResp):
    result: Optional[Dict[str, Any]] = None


class QuotesResp(BaseResp):
    data: List[Dict[str, Any]] = []


class TickStatResp(BaseResp):
    symbol: str = ""
    result: Optional[Dict[str, Any]] = None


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


def _svc(req: Request) -> QuotesService:
    return req.app.state.quotes_service


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/klines", response_model=KlinesResp, summary="K线数据 (GetKlines)")
async def get_klines(
    request: Request,
    symbol: str = Query(..., description="品种, 如 EURUSD"),
    interval: str = Query("M1", description="周期: M1/M5/M15/M30/H1/H4/D1/W1"),
    from_timestamp: int = Query(0, description="起始 Unix 时间戳"),
    limit: int = Query(100, description="最多条数 (最大 5000)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetKlines(_R(symbol=symbol, interval=interval, from_timestamp=from_timestamp, to_timestamp=0, limit=limit), _Ctx())
    # GetKlinesResponse 的 K 线列表在 result.klines
    result = getattr(r, "result", None)
    bars = [_proto_to_dict(b) for b in getattr(result, "klines", [])] if result is not None else []
    return KlinesResp(
        ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now,
        symbol=symbol, period=interval, bars=bars,
    )


@router.get("/klines/history", response_model=KlinesResp, summary="历史K线 (GetHistoryKlines)")
async def get_history_klines(
    request: Request,
    symbol: str = Query(..., description="品种"),
    interval: str = Query("1m", description="周期: 1m (目前仅支持 1m)"),
    from_timestamp: int = Query(..., description="起始时间戳 (必填)"),
    to_timestamp: int = Query(..., description="结束时间戳 (必填)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetHistoryKlines(
        _R(symbol=symbol, interval=interval, from_timestamp=from_timestamp, to_timestamp=to_timestamp), _Ctx()
    )
    # GetHistoryKlinesResponse 的 K 线列表在 result.klines
    result = getattr(r, "result", None)
    bars = [_proto_to_dict(b) for b in getattr(result, "klines", [])] if result is not None else []
    return KlinesResp(
        ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now,
        symbol=symbol, period=interval, bars=bars,
    )


@router.get("/ticks", response_model=TicksResp, summary="Tick数据 (GetTicks)")
async def get_ticks(
    request: Request,
    symbol: str = Query(..., description="品种"),
    from_timestamp: int = Query(0, description="起始时间戳 (0=内存缓存)"),
    to_timestamp: int = Query(0, description="结束时间戳 (0=内存缓存)"),
    limit: int = Query(1000, description="最多条数"),
    _=Depends(require_auth),
):
    r = _svc(request).GetTicks(_R(symbol=symbol, from_timestamp=from_timestamp, to_timestamp=to_timestamp, limit=limit), _Ctx())
    # GetTicksResponse 没有顶层 ticks 字段，tick 列表在 result.data 中
    result = getattr(r, "result", None)
    ticks = [_proto_to_dict(t) for t in getattr(result, "data", [])] if result is not None else []
    return TicksResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, symbol=symbol, ticks=ticks)


@router.get("/latest", response_model=QuoteResp, summary="最新报价 (GetLatestQuote)")
async def get_latest_quote(
    request: Request,
    symbol: str = Query(..., description="品种"),
    _=Depends(require_auth),
):
    r = _svc(request).GetLatestQuote(_R(symbol=symbol), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return QuoteResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/latest-batch", response_model=QuotesResp, summary="批量最新报价 (GetLatestQuotes)")
async def get_latest_quotes(
    request: Request,
    symbols: str = Query(..., description="品种列表, 逗号分隔, 如 EURUSD,GBPUSD"),
    _=Depends(require_auth),
):
    symbol_list = [s.strip() for s in symbols.split(",") if s.strip()]
    r = _svc(request).GetLatestQuotes(_R(symbols=symbol_list), _Ctx())
    # GetLatestQuotesResponse 的行情列表在顶层 quotes 字段
    data = [_proto_to_dict(q) for q in getattr(r, "quotes", [])]
    return QuotesResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/tick-stat", response_model=TickStatResp, summary="Tick 统计-日K (GetTickStat)")
async def get_tick_stat(
    request: Request,
    symbol: str = Query(..., description="品种, 如 EURUSD"),
    _=Depends(require_auth),
):
    r = _svc(request).GetTickStat(_R(symbol=symbol), _Ctx())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return TickStatResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, symbol=symbol, result=result)
