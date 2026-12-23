import common_pb2 as _common_pb2
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class SendOrderRequest(_message.Message):
    __slots__ = ("login", "symbol", "volume", "type", "price", "sl", "tp", "comment", "expiration")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    VOLUME_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    PRICE_FIELD_NUMBER: _ClassVar[int]
    SL_FIELD_NUMBER: _ClassVar[int]
    TP_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    EXPIRATION_FIELD_NUMBER: _ClassVar[int]
    login: int
    symbol: str
    volume: float
    type: str
    price: float
    sl: float
    tp: float
    comment: str
    expiration: str
    def __init__(self, login: _Optional[int] = ..., symbol: _Optional[str] = ..., volume: _Optional[float] = ..., type: _Optional[str] = ..., price: _Optional[float] = ..., sl: _Optional[float] = ..., tp: _Optional[float] = ..., comment: _Optional[str] = ..., expiration: _Optional[str] = ...) -> None: ...

class SendOrderResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("order_id", "deal_id")
        ORDER_ID_FIELD_NUMBER: _ClassVar[int]
        DEAL_ID_FIELD_NUMBER: _ClassVar[int]
        order_id: int
        deal_id: int
        def __init__(self, order_id: _Optional[int] = ..., deal_id: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: SendOrderResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[SendOrderResponse.Result, _Mapping]] = ...) -> None: ...

class UpdateOrderRequest(_message.Message):
    __slots__ = ("order_id", "order")
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_FIELD_NUMBER: _ClassVar[int]
    order_id: int
    order: _common_pb2.MTOrder
    def __init__(self, order_id: _Optional[int] = ..., order: _Optional[_Union[_common_pb2.MTOrder, _Mapping]] = ...) -> None: ...

class UpdateOrderResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class DeleteOrderRequest(_message.Message):
    __slots__ = ("order_id", "login")
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    order_id: int
    login: int
    def __init__(self, order_id: _Optional[int] = ..., login: _Optional[int] = ...) -> None: ...

class DeleteOrderResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class ClosePositionRequest(_message.Message):
    __slots__ = ("login", "position", "volume")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    POSITION_FIELD_NUMBER: _ClassVar[int]
    VOLUME_FIELD_NUMBER: _ClassVar[int]
    login: int
    position: int
    volume: float
    def __init__(self, login: _Optional[int] = ..., position: _Optional[int] = ..., volume: _Optional[float] = ...) -> None: ...

class ClosePositionResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("order_id", "close_price", "close_time", "profit", "deal_id", "profit_confirmed")
        ORDER_ID_FIELD_NUMBER: _ClassVar[int]
        CLOSE_PRICE_FIELD_NUMBER: _ClassVar[int]
        CLOSE_TIME_FIELD_NUMBER: _ClassVar[int]
        PROFIT_FIELD_NUMBER: _ClassVar[int]
        DEAL_ID_FIELD_NUMBER: _ClassVar[int]
        PROFIT_CONFIRMED_FIELD_NUMBER: _ClassVar[int]
        order_id: int
        close_price: float
        close_time: int
        profit: float
        deal_id: int
        profit_confirmed: bool
        def __init__(self, order_id: _Optional[int] = ..., close_price: _Optional[float] = ..., close_time: _Optional[int] = ..., profit: _Optional[float] = ..., deal_id: _Optional[int] = ..., profit_confirmed: bool = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: ClosePositionResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[ClosePositionResponse.Result, _Mapping]] = ...) -> None: ...

class DepositRequest(_message.Message):
    __slots__ = ("login", "amount", "currency", "comment", "enable_trading")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    CURRENCY_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    ENABLE_TRADING_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    currency: str
    comment: str
    enable_trading: bool
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., currency: _Optional[str] = ..., comment: _Optional[str] = ..., enable_trading: bool = ...) -> None: ...

class DepositResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.AccountDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.AccountDetail, _Mapping]] = ...) -> None: ...

class WithdrawRequest(_message.Message):
    __slots__ = ("login", "amount", "currency", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    CURRENCY_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    currency: str
    comment: str
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., currency: _Optional[str] = ..., comment: _Optional[str] = ...) -> None: ...

class WithdrawResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.AccountDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.AccountDetail, _Mapping]] = ...) -> None: ...

class CreditDepositRequest(_message.Message):
    __slots__ = ("login", "amount", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    comment: str
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., comment: _Optional[str] = ...) -> None: ...

class CreditDepositResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.AccountDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.AccountDetail, _Mapping]] = ...) -> None: ...

class CreditWithdrawRequest(_message.Message):
    __slots__ = ("login", "amount", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    comment: str
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., comment: _Optional[str] = ...) -> None: ...

class CreditWithdrawResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.AccountDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.AccountDetail, _Mapping]] = ...) -> None: ...

class RequestFirstRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class RequestFirstResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.MTRequest
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.MTRequest, _Mapping]] = ...) -> None: ...

class RequestLockRequest(_message.Message):
    __slots__ = ("id",)
    ID_FIELD_NUMBER: _ClassVar[int]
    id: int
    def __init__(self, id: _Optional[int] = ...) -> None: ...

class RequestLockResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.MTRequest
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.MTRequest, _Mapping]] = ...) -> None: ...

class RequestConfirmRequest(_message.Message):
    __slots__ = ("id", "confirm")
    ID_FIELD_NUMBER: _ClassVar[int]
    CONFIRM_FIELD_NUMBER: _ClassVar[int]
    id: int
    confirm: _common_pb2.MTConfirm
    def __init__(self, id: _Optional[int] = ..., confirm: _Optional[_Union[_common_pb2.MTConfirm, _Mapping]] = ...) -> None: ...

class RequestConfirmResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class RequestSendRequest(_message.Message):
    __slots__ = ("request",)
    REQUEST_FIELD_NUMBER: _ClassVar[int]
    request: _common_pb2.DealerRequest
    def __init__(self, request: _Optional[_Union[_common_pb2.DealerRequest, _Mapping]] = ...) -> None: ...

class RequestSendResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.DealerResponse
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.DealerResponse, _Mapping]] = ...) -> None: ...
