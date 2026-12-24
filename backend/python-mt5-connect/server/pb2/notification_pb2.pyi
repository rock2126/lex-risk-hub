import common_pb2 as _common_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class StreamEventsRequest(_message.Message):
    __slots__ = ("event_types", "symbols")
    EVENT_TYPES_FIELD_NUMBER: _ClassVar[int]
    SYMBOLS_FIELD_NUMBER: _ClassVar[int]
    event_types: _containers.RepeatedScalarFieldContainer[str]
    symbols: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, event_types: _Optional[_Iterable[str]] = ..., symbols: _Optional[_Iterable[str]] = ...) -> None: ...

class PumpingEvent(_message.Message):
    __slots__ = ("event_id", "event_type", "timestamp", "data_json")
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    DATA_JSON_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    event_type: str
    timestamp: int
    data_json: str
    def __init__(self, event_id: _Optional[str] = ..., event_type: _Optional[str] = ..., timestamp: _Optional[int] = ..., data_json: _Optional[str] = ...) -> None: ...

class SubscribeOrderNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class OrderNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "order_ticket", "login", "symbol", "message", "order")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[OrderNotification.NotificationType]
        SUBSCRIBED: _ClassVar[OrderNotification.NotificationType]
        HEARTBEAT: _ClassVar[OrderNotification.NotificationType]
        ORDER_ADD: _ClassVar[OrderNotification.NotificationType]
        ORDER_UPDATE: _ClassVar[OrderNotification.NotificationType]
        ORDER_DELETE: _ClassVar[OrderNotification.NotificationType]
        ORDER_FILLED: _ClassVar[OrderNotification.NotificationType]
    UNKNOWN: OrderNotification.NotificationType
    SUBSCRIBED: OrderNotification.NotificationType
    HEARTBEAT: OrderNotification.NotificationType
    ORDER_ADD: OrderNotification.NotificationType
    ORDER_UPDATE: OrderNotification.NotificationType
    ORDER_DELETE: OrderNotification.NotificationType
    ORDER_FILLED: OrderNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    ORDER_FIELD_NUMBER: _ClassVar[int]
    notification_type: OrderNotification.NotificationType
    timestamp: int
    order_ticket: int
    login: int
    symbol: str
    message: str
    order: _common_pb2.MTOrder
    def __init__(self, notification_type: _Optional[_Union[OrderNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., order_ticket: _Optional[int] = ..., login: _Optional[int] = ..., symbol: _Optional[str] = ..., message: _Optional[str] = ..., order: _Optional[_Union[_common_pb2.MTOrder, _Mapping]] = ...) -> None: ...

class SubscribeDealNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class DealNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "deal_ticket", "order_ticket", "login", "symbol", "message", "deal")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[DealNotification.NotificationType]
        SUBSCRIBED: _ClassVar[DealNotification.NotificationType]
        HEARTBEAT: _ClassVar[DealNotification.NotificationType]
        DEAL_ADD: _ClassVar[DealNotification.NotificationType]
    UNKNOWN: DealNotification.NotificationType
    SUBSCRIBED: DealNotification.NotificationType
    HEARTBEAT: DealNotification.NotificationType
    DEAL_ADD: DealNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    DEAL_TICKET_FIELD_NUMBER: _ClassVar[int]
    ORDER_TICKET_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DEAL_FIELD_NUMBER: _ClassVar[int]
    notification_type: DealNotification.NotificationType
    timestamp: int
    deal_ticket: int
    order_ticket: int
    login: int
    symbol: str
    message: str
    deal: _common_pb2.MTDeal
    def __init__(self, notification_type: _Optional[_Union[DealNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., deal_ticket: _Optional[int] = ..., order_ticket: _Optional[int] = ..., login: _Optional[int] = ..., symbol: _Optional[str] = ..., message: _Optional[str] = ..., deal: _Optional[_Union[_common_pb2.MTDeal, _Mapping]] = ...) -> None: ...

class SubscribePositionNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class PositionNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "position_ticket", "login", "symbol", "message", "position")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[PositionNotification.NotificationType]
        SUBSCRIBED: _ClassVar[PositionNotification.NotificationType]
        HEARTBEAT: _ClassVar[PositionNotification.NotificationType]
        POSITION_ADD: _ClassVar[PositionNotification.NotificationType]
        POSITION_UPDATE: _ClassVar[PositionNotification.NotificationType]
        POSITION_DELETE: _ClassVar[PositionNotification.NotificationType]
    UNKNOWN: PositionNotification.NotificationType
    SUBSCRIBED: PositionNotification.NotificationType
    HEARTBEAT: PositionNotification.NotificationType
    POSITION_ADD: PositionNotification.NotificationType
    POSITION_UPDATE: PositionNotification.NotificationType
    POSITION_DELETE: PositionNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    POSITION_TICKET_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    POSITION_FIELD_NUMBER: _ClassVar[int]
    notification_type: PositionNotification.NotificationType
    timestamp: int
    position_ticket: int
    login: int
    symbol: str
    message: str
    position: _common_pb2.MTPosition
    def __init__(self, notification_type: _Optional[_Union[PositionNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., position_ticket: _Optional[int] = ..., login: _Optional[int] = ..., symbol: _Optional[str] = ..., message: _Optional[str] = ..., position: _Optional[_Union[_common_pb2.MTPosition, _Mapping]] = ...) -> None: ...

class SubscribeMarginCallNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class MarginCallNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "login", "margin_level", "equity", "margin", "margin_free", "message", "data_json")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[MarginCallNotification.NotificationType]
        SUBSCRIBED: _ClassVar[MarginCallNotification.NotificationType]
        HEARTBEAT: _ClassVar[MarginCallNotification.NotificationType]
        MARGIN_CALL: _ClassVar[MarginCallNotification.NotificationType]
        STOP_OUT: _ClassVar[MarginCallNotification.NotificationType]
    UNKNOWN: MarginCallNotification.NotificationType
    SUBSCRIBED: MarginCallNotification.NotificationType
    HEARTBEAT: MarginCallNotification.NotificationType
    MARGIN_CALL: MarginCallNotification.NotificationType
    STOP_OUT: MarginCallNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    MARGIN_LEVEL_FIELD_NUMBER: _ClassVar[int]
    EQUITY_FIELD_NUMBER: _ClassVar[int]
    MARGIN_FIELD_NUMBER: _ClassVar[int]
    MARGIN_FREE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DATA_JSON_FIELD_NUMBER: _ClassVar[int]
    notification_type: MarginCallNotification.NotificationType
    timestamp: int
    login: int
    margin_level: float
    equity: float
    margin: float
    margin_free: float
    message: str
    data_json: str
    def __init__(self, notification_type: _Optional[_Union[MarginCallNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., login: _Optional[int] = ..., margin_level: _Optional[float] = ..., equity: _Optional[float] = ..., margin: _Optional[float] = ..., margin_free: _Optional[float] = ..., message: _Optional[str] = ..., data_json: _Optional[str] = ...) -> None: ...

class SubscribeUserNotificationsRequest(_message.Message):
    __slots__ = ("event_types",)
    EVENT_TYPES_FIELD_NUMBER: _ClassVar[int]
    event_types: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, event_types: _Optional[_Iterable[str]] = ...) -> None: ...

class UserNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "event_type", "message", "data_json")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[UserNotification.NotificationType]
        SUBSCRIBED: _ClassVar[UserNotification.NotificationType]
        HEARTBEAT: _ClassVar[UserNotification.NotificationType]
        USER_ADD: _ClassVar[UserNotification.NotificationType]
        USER_UPDATE: _ClassVar[UserNotification.NotificationType]
        USER_DELETE: _ClassVar[UserNotification.NotificationType]
    UNKNOWN: UserNotification.NotificationType
    SUBSCRIBED: UserNotification.NotificationType
    HEARTBEAT: UserNotification.NotificationType
    USER_ADD: UserNotification.NotificationType
    USER_UPDATE: UserNotification.NotificationType
    USER_DELETE: UserNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    EVENT_TYPE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DATA_JSON_FIELD_NUMBER: _ClassVar[int]
    notification_type: UserNotification.NotificationType
    timestamp: int
    event_type: str
    message: str
    data_json: str
    def __init__(self, notification_type: _Optional[_Union[UserNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., event_type: _Optional[str] = ..., message: _Optional[str] = ..., data_json: _Optional[str] = ...) -> None: ...

class SubscribeQuotesRequest(_message.Message):
    __slots__ = ("symbols",)
    SYMBOLS_FIELD_NUMBER: _ClassVar[int]
    symbols: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, symbols: _Optional[_Iterable[str]] = ...) -> None: ...

class QuoteNotification(_message.Message):
    __slots__ = ("timestamp", "quotes", "message")
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    QUOTES_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    timestamp: int
    quotes: _containers.RepeatedCompositeFieldContainer[_common_pb2.Quote]
    message: str
    def __init__(self, timestamp: _Optional[int] = ..., quotes: _Optional[_Iterable[_Union[_common_pb2.Quote, _Mapping]]] = ..., message: _Optional[str] = ...) -> None: ...
