import common_pb2 as _common_pb2
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class SendOrderRequest(_message.Message):
    __slots__ = ("login", "symbol", "volume_lots", "order_type", "price_order", "price_trigger", "price_sl", "price_tp", "type_time", "expiration", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    VOLUME_LOTS_FIELD_NUMBER: _ClassVar[int]
    ORDER_TYPE_FIELD_NUMBER: _ClassVar[int]
    PRICE_ORDER_FIELD_NUMBER: _ClassVar[int]
    PRICE_TRIGGER_FIELD_NUMBER: _ClassVar[int]
    PRICE_SL_FIELD_NUMBER: _ClassVar[int]
    PRICE_TP_FIELD_NUMBER: _ClassVar[int]
    TYPE_TIME_FIELD_NUMBER: _ClassVar[int]
    EXPIRATION_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    symbol: str
    volume_lots: float
    order_type: str
    price_order: float
    price_trigger: float
    price_sl: float
    price_tp: float
    type_time: str
    expiration: str
    comment: str
    def __init__(self, login: _Optional[int] = ..., symbol: _Optional[str] = ..., volume_lots: _Optional[float] = ..., order_type: _Optional[str] = ..., price_order: _Optional[float] = ..., price_trigger: _Optional[float] = ..., price_sl: _Optional[float] = ..., price_tp: _Optional[float] = ..., type_time: _Optional[str] = ..., expiration: _Optional[str] = ..., comment: _Optional[str] = ...) -> None: ...

class SendOrderResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("order_ticket", "deal_ticket")
        ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
        DEAL_TICKET_FIELD_NUMBER: _ClassVar[int]
        order_ticket: int
        deal_ticket: int
        def __init__(self, order_ticket: _Optional[int] = ..., deal_ticket: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: SendOrderResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[SendOrderResponse.Result, _Mapping]] = ...) -> None: ...

class ModifyOrderRequest(_message.Message):
    __slots__ = ("login", "order_ticket", "price_order", "price_trigger", "price_sl", "price_tp", "type_time", "time_expiration", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
    PRICE_ORDER_FIELD_NUMBER: _ClassVar[int]
    PRICE_TRIGGER_FIELD_NUMBER: _ClassVar[int]
    PRICE_SL_FIELD_NUMBER: _ClassVar[int]
    PRICE_TP_FIELD_NUMBER: _ClassVar[int]
    TYPE_TIME_FIELD_NUMBER: _ClassVar[int]
    TIME_EXPIRATION_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    order_ticket: int
    price_order: float
    price_trigger: float
    price_sl: float
    price_tp: float
    type_time: str
    time_expiration: int
    comment: str
    def __init__(self, login: _Optional[int] = ..., order_ticket: _Optional[int] = ..., price_order: _Optional[float] = ..., price_trigger: _Optional[float] = ..., price_sl: _Optional[float] = ..., price_tp: _Optional[float] = ..., type_time: _Optional[str] = ..., time_expiration: _Optional[int] = ..., comment: _Optional[str] = ...) -> None: ...

class ModifyOrderResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class ModifyPositionRequest(_message.Message):
    __slots__ = ("login", "position_ticket", "price_sl", "price_tp")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    POSITION_TICKET_FIELD_NUMBER: _ClassVar[int]
    PRICE_SL_FIELD_NUMBER: _ClassVar[int]
    PRICE_TP_FIELD_NUMBER: _ClassVar[int]
    login: int
    position_ticket: int
    price_sl: float
    price_tp: float
    def __init__(self, login: _Optional[int] = ..., position_ticket: _Optional[int] = ..., price_sl: _Optional[float] = ..., price_tp: _Optional[float] = ...) -> None: ...

class ModifyPositionResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class CancelOrderRequest(_message.Message):
    __slots__ = ("order_ticket", "login")
    ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    order_ticket: int
    login: int
    def __init__(self, order_ticket: _Optional[int] = ..., login: _Optional[int] = ...) -> None: ...

class CancelOrderResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...

class ClosePositionRequest(_message.Message):
    __slots__ = ("login", "position_ticket", "volume_lots")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    POSITION_TICKET_FIELD_NUMBER: _ClassVar[int]
    VOLUME_LOTS_FIELD_NUMBER: _ClassVar[int]
    login: int
    position_ticket: int
    volume_lots: float
    def __init__(self, login: _Optional[int] = ..., position_ticket: _Optional[int] = ..., volume_lots: _Optional[float] = ...) -> None: ...

class ClosePositionResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("order_ticket", "deal_ticket", "close_price", "close_time", "profit", "profit_confirmed")
        ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
        DEAL_TICKET_FIELD_NUMBER: _ClassVar[int]
        CLOSE_PRICE_FIELD_NUMBER: _ClassVar[int]
        CLOSE_TIME_FIELD_NUMBER: _ClassVar[int]
        PROFIT_FIELD_NUMBER: _ClassVar[int]
        PROFIT_CONFIRMED_FIELD_NUMBER: _ClassVar[int]
        order_ticket: int
        deal_ticket: int
        close_price: float
        close_time: int
        profit: float
        profit_confirmed: bool
        def __init__(self, order_ticket: _Optional[int] = ..., deal_ticket: _Optional[int] = ..., close_price: _Optional[float] = ..., close_time: _Optional[int] = ..., profit: _Optional[float] = ..., profit_confirmed: bool = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: ClosePositionResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[ClosePositionResponse.Result, _Mapping]] = ...) -> None: ...

class DealerGetRequestRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class DealerGetRequestResponse(_message.Message):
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

class DealerLockRequestRequest(_message.Message):
    __slots__ = ("request_id",)
    REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    request_id: int
    def __init__(self, request_id: _Optional[int] = ...) -> None: ...

class DealerLockRequestResponse(_message.Message):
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

class DealerAnswerRequestRequest(_message.Message):
    __slots__ = ("request_id", "confirm")
    REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    CONFIRM_FIELD_NUMBER: _ClassVar[int]
    request_id: int
    confirm: _common_pb2.MTConfirm
    def __init__(self, request_id: _Optional[int] = ..., confirm: _Optional[_Union[_common_pb2.MTConfirm, _Mapping]] = ...) -> None: ...

class DealerAnswerRequestResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...
