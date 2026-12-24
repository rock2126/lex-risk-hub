from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetAccountSummaryRequest(_message.Message):
    __slots__ = ("group",)
    GROUP_FIELD_NUMBER: _ClassVar[int]
    group: str
    def __init__(self, group: _Optional[str] = ...) -> None: ...

class GetAccountSummaryResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("total_accounts", "total_balance", "total_equity", "total_profit", "active_positions", "total_margin", "total_margin_free")
        TOTAL_ACCOUNTS_FIELD_NUMBER: _ClassVar[int]
        TOTAL_BALANCE_FIELD_NUMBER: _ClassVar[int]
        TOTAL_EQUITY_FIELD_NUMBER: _ClassVar[int]
        TOTAL_PROFIT_FIELD_NUMBER: _ClassVar[int]
        ACTIVE_POSITIONS_FIELD_NUMBER: _ClassVar[int]
        TOTAL_MARGIN_FIELD_NUMBER: _ClassVar[int]
        TOTAL_MARGIN_FREE_FIELD_NUMBER: _ClassVar[int]
        total_accounts: int
        total_balance: float
        total_equity: float
        total_profit: float
        active_positions: int
        total_margin: float
        total_margin_free: float
        def __init__(self, total_accounts: _Optional[int] = ..., total_balance: _Optional[float] = ..., total_equity: _Optional[float] = ..., total_profit: _Optional[float] = ..., active_positions: _Optional[int] = ..., total_margin: _Optional[float] = ..., total_margin_free: _Optional[float] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetAccountSummaryResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetAccountSummaryResponse.Result, _Mapping]] = ...) -> None: ...

class GetCurrencySummaryRequest(_message.Message):
    __slots__ = ("group",)
    GROUP_FIELD_NUMBER: _ClassVar[int]
    group: str
    def __init__(self, group: _Optional[str] = ...) -> None: ...

class GetCurrencySummaryResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("stats",)
        STATS_FIELD_NUMBER: _ClassVar[int]
        stats: _containers.RepeatedCompositeFieldContainer[GetCurrencySummaryResponse.CurrencyStats]
        def __init__(self, stats: _Optional[_Iterable[_Union[GetCurrencySummaryResponse.CurrencyStats, _Mapping]]] = ...) -> None: ...
    class CurrencyStats(_message.Message):
        __slots__ = ("currency", "total_balance", "account_count")
        CURRENCY_FIELD_NUMBER: _ClassVar[int]
        TOTAL_BALANCE_FIELD_NUMBER: _ClassVar[int]
        ACCOUNT_COUNT_FIELD_NUMBER: _ClassVar[int]
        currency: str
        total_balance: float
        account_count: int
        def __init__(self, currency: _Optional[str] = ..., total_balance: _Optional[float] = ..., account_count: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetCurrencySummaryResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetCurrencySummaryResponse.Result, _Mapping]] = ...) -> None: ...

class GetDailyReportRequest(_message.Message):
    __slots__ = ("date", "group")
    DATE_FIELD_NUMBER: _ClassVar[int]
    GROUP_FIELD_NUMBER: _ClassVar[int]
    date: int
    group: str
    def __init__(self, date: _Optional[int] = ..., group: _Optional[str] = ...) -> None: ...

class GetDailyReportResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("date", "total_deposit", "total_withdrawal", "total_profit", "total_orders", "total_deals", "new_accounts", "total_volume_lots")
        DATE_FIELD_NUMBER: _ClassVar[int]
        TOTAL_DEPOSIT_FIELD_NUMBER: _ClassVar[int]
        TOTAL_WITHDRAWAL_FIELD_NUMBER: _ClassVar[int]
        TOTAL_PROFIT_FIELD_NUMBER: _ClassVar[int]
        TOTAL_ORDERS_FIELD_NUMBER: _ClassVar[int]
        TOTAL_DEALS_FIELD_NUMBER: _ClassVar[int]
        NEW_ACCOUNTS_FIELD_NUMBER: _ClassVar[int]
        TOTAL_VOLUME_LOTS_FIELD_NUMBER: _ClassVar[int]
        date: int
        total_deposit: float
        total_withdrawal: float
        total_profit: float
        total_orders: int
        total_deals: int
        new_accounts: int
        total_volume_lots: float
        def __init__(self, date: _Optional[int] = ..., total_deposit: _Optional[float] = ..., total_withdrawal: _Optional[float] = ..., total_profit: _Optional[float] = ..., total_orders: _Optional[int] = ..., total_deals: _Optional[int] = ..., new_accounts: _Optional[int] = ..., total_volume_lots: _Optional[float] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetDailyReportResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetDailyReportResponse.Result, _Mapping]] = ...) -> None: ...

class GenerateReportRequest(_message.Message):
    __slots__ = ("report_type", "from_time", "to_time", "group", "format", "login")
    REPORT_TYPE_FIELD_NUMBER: _ClassVar[int]
    FROM_TIME_FIELD_NUMBER: _ClassVar[int]
    TO_TIME_FIELD_NUMBER: _ClassVar[int]
    GROUP_FIELD_NUMBER: _ClassVar[int]
    FORMAT_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    report_type: str
    from_time: int
    to_time: int
    group: str
    format: str
    login: int
    def __init__(self, report_type: _Optional[str] = ..., from_time: _Optional[int] = ..., to_time: _Optional[int] = ..., group: _Optional[str] = ..., format: _Optional[str] = ..., login: _Optional[int] = ...) -> None: ...

class GenerateReportResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("report_id", "data")
        REPORT_ID_FIELD_NUMBER: _ClassVar[int]
        DATA_FIELD_NUMBER: _ClassVar[int]
        report_id: str
        data: str
        def __init__(self, report_id: _Optional[str] = ..., data: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GenerateReportResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GenerateReportResponse.Result, _Mapping]] = ...) -> None: ...

class GetJournalLogsRequest(_message.Message):
    __slots__ = ("from_time", "to_time", "level", "limit")
    FROM_TIME_FIELD_NUMBER: _ClassVar[int]
    TO_TIME_FIELD_NUMBER: _ClassVar[int]
    LEVEL_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    from_time: int
    to_time: int
    level: str
    limit: int
    def __init__(self, from_time: _Optional[int] = ..., to_time: _Optional[int] = ..., level: _Optional[str] = ..., limit: _Optional[int] = ...) -> None: ...

class GetJournalLogsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("entries",)
        ENTRIES_FIELD_NUMBER: _ClassVar[int]
        entries: _containers.RepeatedCompositeFieldContainer[GetJournalLogsResponse.JournalEntry]
        def __init__(self, entries: _Optional[_Iterable[_Union[GetJournalLogsResponse.JournalEntry, _Mapping]]] = ...) -> None: ...
    class JournalEntry(_message.Message):
        __slots__ = ("time", "level", "source", "message")
        TIME_FIELD_NUMBER: _ClassVar[int]
        LEVEL_FIELD_NUMBER: _ClassVar[int]
        SOURCE_FIELD_NUMBER: _ClassVar[int]
        MESSAGE_FIELD_NUMBER: _ClassVar[int]
        time: int
        level: str
        source: str
        message: str
        def __init__(self, time: _Optional[int] = ..., level: _Optional[str] = ..., source: _Optional[str] = ..., message: _Optional[str] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetJournalLogsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetJournalLogsResponse.Result, _Mapping]] = ...) -> None: ...

class GetMarketSummaryRequest(_message.Message):
    __slots__ = ("symbol", "group")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    GROUP_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    group: str
    def __init__(self, symbol: _Optional[str] = ..., group: _Optional[str] = ...) -> None: ...

class GetMarketSummaryResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("data",)
        DATA_FIELD_NUMBER: _ClassVar[int]
        data: _containers.RepeatedCompositeFieldContainer[SymbolSummary]
        def __init__(self, data: _Optional[_Iterable[_Union[SymbolSummary, _Mapping]]] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetMarketSummaryResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetMarketSummaryResponse.Result, _Mapping]] = ...) -> None: ...

class SymbolSummary(_message.Message):
    __slots__ = ("symbol", "digits", "position_clients", "volume_buy_clients", "volume_sell_clients", "volume_net", "price_buy_clients", "price_sell_clients", "profit_clients", "profit_full_clients", "profit_uncovered", "profit_uncovered_full")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    DIGITS_FIELD_NUMBER: _ClassVar[int]
    POSITION_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    VOLUME_BUY_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    VOLUME_SELL_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    VOLUME_NET_FIELD_NUMBER: _ClassVar[int]
    PRICE_BUY_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    PRICE_SELL_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    PROFIT_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    PROFIT_FULL_CLIENTS_FIELD_NUMBER: _ClassVar[int]
    PROFIT_UNCOVERED_FIELD_NUMBER: _ClassVar[int]
    PROFIT_UNCOVERED_FULL_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    digits: int
    position_clients: int
    volume_buy_clients: float
    volume_sell_clients: float
    volume_net: float
    price_buy_clients: float
    price_sell_clients: float
    profit_clients: float
    profit_full_clients: float
    profit_uncovered: float
    profit_uncovered_full: float
    def __init__(self, symbol: _Optional[str] = ..., digits: _Optional[int] = ..., position_clients: _Optional[int] = ..., volume_buy_clients: _Optional[float] = ..., volume_sell_clients: _Optional[float] = ..., volume_net: _Optional[float] = ..., price_buy_clients: _Optional[float] = ..., price_sell_clients: _Optional[float] = ..., profit_clients: _Optional[float] = ..., profit_full_clients: _Optional[float] = ..., profit_uncovered: _Optional[float] = ..., profit_uncovered_full: _Optional[float] = ...) -> None: ...
