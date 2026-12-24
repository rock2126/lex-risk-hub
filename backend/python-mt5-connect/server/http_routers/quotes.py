from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from http_utils import HttpRpcContext, RpcRequestProxy, require_auth
from services.quotes_service import QuotesService

router = APIRouter()


class BaseResp(BaseModel):
    ret_code: int
    ret_msg: str
    time_now: int = 0


class ChartBarsResp(BaseResp):
    symbol: str = ""
    timeframe: str = ""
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


@router.get("/bars", response_model=ChartBarsResp, summary="图表 K 线数据 (GetChartBars)")
def get_chart_bars(
    request: Request,
    symbol: str = Query(..., description="品种, 如 EURUSD"),
    timeframe: str = Query("M1", description="周期: M1/M5/M15/M30/H1/H4/D1/W1"),
    from_time: int = Query(0, description="起始 Unix 时间戳"),
    to_time: int = Query(0, description="结束 Unix 时间戳"),
    limit: int = Query(100, description="最多条数 (最大 5000)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetChartBars(
        RpcRequestProxy(
            symbol=symbol,
            timeframe=timeframe,
            from_time=from_time,
            to_time=to_time,
            limit=limit,
        ),
        HttpRpcContext(),
    )
    result = getattr(r, "result", None)
    bars = [_proto_to_dict(b) for b in getattr(result, "bars", [])] if result is not None else []
    return ChartBarsResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        symbol=symbol,
        timeframe=timeframe,
        bars=bars,
    )


@router.get("/bars/history", response_model=ChartBarsResp, summary="历史 K 线 (GetHistoryBars)")
def get_history_bars(
    request: Request,
    symbol: str = Query(..., description="品种"),
    timeframe: str = Query("M1", description="周期: M1/M5/M15/M30/H1/H4/D1/W1"),
    from_time: int = Query(..., description="起始时间戳 (必填)"),
    to_time: int = Query(..., description="结束时间戳 (必填)"),
    _=Depends(require_auth),
):
    r = _svc(request).GetHistoryBars(
        RpcRequestProxy(symbol=symbol, timeframe=timeframe, from_time=from_time, to_time=to_time),
        HttpRpcContext(),
    )
    result = getattr(r, "result", None)
    bars = [_proto_to_dict(b) for b in getattr(result, "bars", [])] if result is not None else []
    return ChartBarsResp(
        ret_code=r.ret_code,
        ret_msg=r.ret_msg,
        time_now=r.time_now,
        symbol=symbol,
        timeframe=timeframe,
        bars=bars,
    )


@router.get("/ticks", response_model=TicksResp, summary="Tick 数据 (GetTicks)")
def get_ticks(
    request: Request,
    symbol: str = Query(..., description="品种"),
    from_time: int = Query(0, description="起始时间戳 (0=内存缓存)"),
    to_time: int = Query(0, description="结束时间戳 (0=内存缓存)"),
    limit: int = Query(1000, description="最多条数"),
    _=Depends(require_auth),
):
    r = _svc(request).GetTicks(
        RpcRequestProxy(symbol=symbol, from_time=from_time, to_time=to_time, limit=limit),
        HttpRpcContext(),
    )
    result = getattr(r, "result", None)
    ticks = [_proto_to_dict(t) for t in getattr(result, "data", [])] if result is not None else []
    return TicksResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, symbol=symbol, ticks=ticks)


@router.get("/latest", response_model=QuoteResp, summary="最新报价 (GetLatestQuote)")
def get_latest_quote(
    request: Request,
    symbol: str = Query(..., description="品种"),
    _=Depends(require_auth),
):
    r = _svc(request).GetLatestQuote(RpcRequestProxy(symbol=symbol), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return QuoteResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, result=result)


@router.get("/latest/batch", response_model=QuotesResp, summary="批量最新报价 (GetLatestQuotes)")
def get_latest_quotes(
    request: Request,
    symbols: str = Query(..., description="品种列表, 逗号分隔, 如 EURUSD,GBPUSD"),
    _=Depends(require_auth),
):
    symbol_list = [s.strip() for s in symbols.split(",") if s.strip()]
    r = _svc(request).GetLatestQuotes(RpcRequestProxy(symbols=symbol_list), HttpRpcContext())
    result = getattr(r, "result", None)
    data = [_proto_to_dict(q) for q in getattr(result, "data", [])] if result is not None else []
    return QuotesResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, data=data)


@router.get("/tick-stat", response_model=TickStatResp, summary="Tick 统计 (GetTickStat)")
def get_tick_stat(
    request: Request,
    symbol: str = Query(..., description="品种, 如 EURUSD"),
    _=Depends(require_auth),
):
    r = _svc(request).GetTickStat(RpcRequestProxy(symbol=symbol), HttpRpcContext())
    result = _proto_to_dict(getattr(r, "result", None)) if r.ret_code == 0 else None
    return TickStatResp(ret_code=r.ret_code, ret_msg=r.ret_msg, time_now=r.time_now, symbol=symbol, result=result)
