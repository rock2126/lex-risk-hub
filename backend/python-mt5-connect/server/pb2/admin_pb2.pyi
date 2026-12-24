import common_pb2 as _common_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class AddUserRequest(_message.Message):
    __slots__ = ("login", "group", "name", "email", "rights", "company", "city", "phone", "comment", "status", "phone_password", "first_name", "last_name", "middle_name", "leverage", "agent", "limit_orders", "master_password", "investor_password")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    GROUP_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    EMAIL_FIELD_NUMBER: _ClassVar[int]
    RIGHTS_FIELD_NUMBER: _ClassVar[int]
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
    MASTER_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    INVESTOR_PASSWORD_FIELD_NUMBER: _ClassVar[int]
    login: int
    group: str
    name: str
    email: str
    rights: str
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
    master_password: str
    investor_password: str
    def __init__(self, login: _Optional[int] = ..., group: _Optional[str] = ..., name: _Optional[str] = ..., email: _Optional[str] = ..., rights: _Optional[str] = ..., company: _Optional[str] = ..., city: _Optional[str] = ..., phone: _Optional[str] = ..., comment: _Optional[str] = ..., status: _Optional[str] = ..., phone_password: _Optional[str] = ..., first_name: _Optional[str] = ..., last_name: _Optional[str] = ..., middle_name: _Optional[str] = ..., leverage: _Optional[int] = ..., agent: _Optional[int] = ..., limit_orders: _Optional[int] = ..., master_password: _Optional[str] = ..., investor_password: _Optional[str] = ...) -> None: ...

class AddUserResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.MTUser
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.MTUser, _Mapping]] = ...) -> None: ...

class UpdateUserRequest(_message.Message):
    __slots__ = ("login", "master_password", "group", "leverage", "first_name", "last_name", "status", "agent", "name", "investor_password", "email", "phone", "company", "city", "middle_name", "comment", "rights")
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
    RIGHTS_FIELD_NUMBER: _ClassVar[int]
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
    rights: int
    def __init__(self, login: _Optional[int] = ..., master_password: _Optional[str] = ..., group: _Optional[str] = ..., leverage: _Optional[int] = ..., first_name: _Optional[str] = ..., last_name: _Optional[str] = ..., status: _Optional[str] = ..., agent: _Optional[int] = ..., name: _Optional[str] = ..., investor_password: _Optional[str] = ..., email: _Optional[str] = ..., phone: _Optional[str] = ..., company: _Optional[str] = ..., city: _Optional[str] = ..., middle_name: _Optional[str] = ..., comment: _Optional[str] = ..., rights: _Optional[int] = ...) -> None: ...

class UpdateUserResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: _common_pb2.MTUser
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[_common_pb2.MTUser, _Mapping]] = ...) -> None: ...

class UpsertSymbolRequest(_message.Message):
    __slots__ = ("symbol",)
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    symbol: _common_pb2.MTConSymbol
    def __init__(self, symbol: _Optional[_Union[_common_pb2.MTConSymbol, _Mapping]] = ...) -> None: ...

class UpsertSymbolResponse(_message.Message):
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

class GetSpreadConfigRequest(_message.Message):
    __slots__ = ("symbol",)
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    def __init__(self, symbol: _Optional[str] = ...) -> None: ...

class GetSpreadConfigResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("spreads",)
        SPREADS_FIELD_NUMBER: _ClassVar[int]
        spreads: _containers.RepeatedCompositeFieldContainer[GetSpreadConfigResponse.SpreadConfig]
        def __init__(self, spreads: _Optional[_Iterable[_Union[GetSpreadConfigResponse.SpreadConfig, _Mapping]]] = ...) -> None: ...
    class SpreadConfig(_message.Message):
        __slots__ = ("symbol", "spread", "spread_balance")
        SYMBOL_FIELD_NUMBER: _ClassVar[int]
        SPREAD_FIELD_NUMBER: _ClassVar[int]
        SPREAD_BALANCE_FIELD_NUMBER: _ClassVar[int]
        symbol: str
        spread: int
        spread_balance: int
        def __init__(self, symbol: _Optional[str] = ..., spread: _Optional[int] = ..., spread_balance: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: GetSpreadConfigResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[GetSpreadConfigResponse.Result, _Mapping]] = ...) -> None: ...

class UpdateSpreadRequest(_message.Message):
    __slots__ = ("symbol", "spread", "spread_balance")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    SPREAD_FIELD_NUMBER: _ClassVar[int]
    SPREAD_BALANCE_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    spread: int
    spread_balance: int
    def __init__(self, symbol: _Optional[str] = ..., spread: _Optional[int] = ..., spread_balance: _Optional[int] = ...) -> None: ...

class UpdateSpreadResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now")
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ...) -> None: ...
