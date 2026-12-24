from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class DepositRequest(_message.Message):
    __slots__ = ("login", "amount", "comment", "enable_trading")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    ENABLE_TRADING_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    comment: str
    enable_trading: bool
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., comment: _Optional[str] = ..., enable_trading: bool = ...) -> None: ...

class WithdrawRequest(_message.Message):
    __slots__ = ("login", "amount", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    comment: str
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., comment: _Optional[str] = ...) -> None: ...

class CreditDepositRequest(_message.Message):
    __slots__ = ("login", "amount", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    comment: str
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., comment: _Optional[str] = ...) -> None: ...

class CreditWithdrawRequest(_message.Message):
    __slots__ = ("login", "amount", "comment")
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    AMOUNT_FIELD_NUMBER: _ClassVar[int]
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    login: int
    amount: float
    comment: str
    def __init__(self, login: _Optional[int] = ..., amount: _Optional[float] = ..., comment: _Optional[str] = ...) -> None: ...

class BalanceOperationResponse(_message.Message):
    __slots__ = ("ret_code", "ret_msg", "time_now", "result")
    class Result(_message.Message):
        __slots__ = ("login", "deal_ticket")
        LOGIN_FIELD_NUMBER: _ClassVar[int]
        DEAL_TICKET_FIELD_NUMBER: _ClassVar[int]
        login: int
        deal_ticket: int
        def __init__(self, login: _Optional[int] = ..., deal_ticket: _Optional[int] = ...) -> None: ...
    RET_CODE_FIELD_NUMBER: _ClassVar[int]
    RET_MSG_FIELD_NUMBER: _ClassVar[int]
    TIME_NOW_FIELD_NUMBER: _ClassVar[int]
    RESULT_FIELD_NUMBER: _ClassVar[int]
    ret_code: int
    ret_msg: str
    time_now: int
    result: BalanceOperationResponse.Result
    def __init__(self, ret_code: _Optional[int] = ..., ret_msg: _Optional[str] = ..., time_now: _Optional[int] = ..., result: _Optional[_Union[BalanceOperationResponse.Result, _Mapping]] = ...) -> None: ...
