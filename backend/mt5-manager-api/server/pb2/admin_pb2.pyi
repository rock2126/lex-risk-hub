import common_pb2 as _common_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class AddUserRequest(_message.Message):
    __slots__ = ("login", "group", "balance", "name", "email", "rights", "registration", "company", "city", "phone", "comment", "status", "phone_password", "first_name", "last_name", "middle_name", "leverage", "agent", "limit_orders", "credit", "master_password", "investor_password")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    GROUP_FIELD_NUMBER: _ClassVar[int]
    BALANCE_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    RIGHTS_FIELD_NUMBER: _ClassVar[int]
    REGISTRATION_FIELD_NUMBER: _ClassVar[int]
    COMPANY_FIELD_NUMBER: _ClassVar[int]
    CITY_FIELD_NUMBER: _ClassVar[int]
    PHONE_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    PHONE_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    FIRST_NAME_FIELD_NUMBER: _ClassVar[int]
    LAST_NAME_FIELD_NUMBER: _ClassVar[int]
    MIDDLE_NAME_FIELD_NUMBER: _ClassVar[int]
    LEVERAGE_FIELD_NUMBER: _ClassVar[int]
    AGENT_FIELD_NUMBER: _ClassVar[int]
    LIMIT_ORDERS_FIELD_NUMBER: _ClassVar[int]
    CREDIT_FIELD_NUMBER: _ClassVar[int]
    MASTER_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    INVESTOR_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    login: int
    group: str
    balance: float
    name: str
    email: str
    rights: str
    registration: int
    company: str
    city: str
    phone: str
    comment: str
    status: str
    phone_password: str
    first_name: str
    last_name: str
    middle_name: str
    leverage: int
    agent: int
    limit_orders: int
    credit: float
    master_password: str
    investor_password: str
    def __init__(self, login: _Optional[int] = ..., group: _Optional[str] = ..., balance: _Optional[float] = ..., name: _Optional[str] = ..., email: _Optional[str] = ..., rights: _Optional[str] = ..., registration: _Optional[int] = ..., company: _Optional[str] = ..., city: _Optional[str] = ..., phone: _Optional[str] = ..., comment: _Optional[str] = ..., status: _Optional[str] = ..., phone_password: _Optional[str] = ..., first_name: _Optional[str] = ..., last_name: _Optional[str] = ..., middle_name: _Optional[str] = ..., leverage: _Optional[int] = ..., agent: _Optional[int] = ..., limit_orders: _Optional[int] = ..., credit: _Optional[float] = ..., master_password: _Optional[str] = ..., investor_password: _Optional[str] = ...) -> None: ...

class AddUserResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.UserDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.UserDetail, _Mapping]] = ...) -> None: ...

class UpdateUserRequest(_message.Message):
    __slots__ = ("login", "master_password", "group", "leverage", "first_name", "last_name", "status", "agent", "name", "investor_password", "email", "phone", "company", "city", "middle_name", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    MASTER_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    GROUP_FIELD_NUMBER: _ClassVar[int]
    LEVERAGE_FIELD_NUMBER: _ClassVar[int]
    FIRST_NAME_FIELD_NUMBER: _ClassVar[int]
    LAST_NAME_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    AGENT_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    INVESTOR_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    PHONE_FIELD_NUMBER: _ClassVar[int]
    COMPANY_FIELD_NUMBER: _ClassVar[int]
    CITY_FIELD_NUMBER: _ClassVar[int]
    MIDDLE_NAME_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    master_password: str
    group: str
    leverage: int
    first_name: str
    last_name: str
    status: str
    agent: int
    name: str
    investor_password: str
    email: str
    phone: str
    company: str
    city: str
    middle_name: str
    comment: str
    def __init__(self, login: _Optional[int] = ..., master_password: _Optional[str] = ..., group: _Optional[str] = ..., leverage: _Optional[int] = ..., first_name: _Optional[str] = ..., last_name: _Optional[str] = ..., status: _Optional[str] = ..., agent: _Optional[int] = ..., name: _Optional[str] = ..., investor_password: _Optional[str] = ..., email: _Optional[str] = ..., phone: _Optional[str] = ..., company: _Optional[str] = ..., city: _Optional[str] = ..., middle_name: _Optional[str] = ..., comment: _Optional[str] = ...) -> None: ...

class UpdateUserResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.UserDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.UserDetail, _Mapping]] = ...) -> None: ...

class GetUserRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class GetUserResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.UserDetail
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.UserDetail, _Mapping]] = ...) -> None: ...

class GetUsersFromGroupRequest(_message.Message):
    __slots__ = ("group",)
    GROUP_FIELD_NUMBER: _ClassVar[int]
    group: str
    def __init__(self, group: _Optional[str] = ...) -> None: ...

class GetUsersFromGroupResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("data",)
        DATA_FIELD_NUMBER: _ClassVar[int]
        data: _containers.RepeatedCompositeFieldContainer[_common_pb2.MTUser]
        def __init__(self, data: _Optional[_Iterable[_Union[_common_pb2.MTUser, _Mapping]]] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetUsersFromGroupResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetUsersFromGroupResponse.Result, _Mapping]] = ...) -> None: ...

class GetUsersTotalRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetUsersTotalResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("total",)
        TOTAL_FIELD_NUMBER: _ClassVar[int]
        total: int
        def __init__(self, total: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetUsersTotalResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetUsersTotalResponse.Result, _Mapping]] = ...) -> None: ...

class GetAllGroupsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetAllGroupsResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("data",)
        DATA_FIELD_NUMBER: _ClassVar[int]
        data: _containers.RepeatedCompositeFieldContainer[MTConGroup]
        def __init__(self, data: _Optional[_Iterable[_Union[MTConGroup, _Mapping]]] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetAllGroupsResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetAllGroupsResponse.Result, _Mapping]] = ...) -> None: ...

class MTConGroup(_message.Message):
    __slots__ = ("group", "currency", "description", "margin_call", "margin_stopout", "margin_mode", "trade_rights", "color", "symbols")
    GROUP_FIELD_NUMBER: _ClassVar[int]
    CURRENCY_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    MARGIN_CALL_FIELD_NUMBER: _ClassVar[int]
    MARGIN_STOPOUT_FIELD_NUMBER: _ClassVar[int]
    MARGIN_MODE_FIELD_NUMBER: _ClassVar[int]
    TRADE_RIGHTS_FIELD_NUMBER: _ClassVar[int]
    COLOR_FIELD_NUMBER: _ClassVar[int]
    SYMBOLS_FIELD_NUMBER: _ClassVar[int]
    group: str
    currency: str
    description: str
    margin_call: int
    margin_stopout: int
    margin_mode: int
    trade_rights: int
    color: int
    symbols: _containers.RepeatedCompositeFieldContainer[MTConGroupSymbol]
    def __init__(self, group: _Optional[str] = ..., currency: _Optional[str] = ..., description: _Optional[str] = ..., margin_call: _Optional[int] = ..., margin_stopout: _Optional[int] = ..., margin_mode: _Optional[int] = ..., trade_rights: _Optional[int] = ..., color: _Optional[int] = ..., symbols: _Optional[_Iterable[_Union[MTConGroupSymbol, _Mapping]]] = ...) -> None: ...

class MTConGroupSymbol(_message.Message):
    __slots__ = ("path", "spread_diff", "spread_diff_balance")
    PATH_FIELD_NUMBER: _ClassVar[int]
    SPREAD_DIFF_FIELD_NUMBER: _ClassVar[int]
    SPREAD_DIFF_BALANCE_FIELD_NUMBER: _ClassVar[int]
    path: str
    spread_diff: int
    spread_diff_balance: int
    def __init__(self, path: _Optional[str] = ..., spread_diff: _Optional[int] = ..., spread_diff_balance: _Optional[int] = ...) -> None: ...

class CreateOrUpdateSymbolRequest(_message.Message):
    __slots__ = ("symbol",)
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    symbol: _common_pb2.MTConSymbol
    def __init__(self, symbol: _Optional[_Union[_common_pb2.MTConSymbol, _Mapping]] = ...) -> None: ...

class CreateOrUpdateSymbolResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.MTConSymbol
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.MTConSymbol, _Mapping]] = ...) -> None: ...

class DeleteSymbolRequest(_message.Message):
    __slots__ = ("symbol",)
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    def __init__(self, symbol: _Optional[str] = ...) -> None: ...

class DeleteSymbolResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...
