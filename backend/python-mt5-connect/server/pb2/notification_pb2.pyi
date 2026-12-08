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
    __slots__ = ("notification_type", "timestamp", "order_id", "login", "symbol", "message", "order")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[OrderNotification.NotificationType]
        SUBSCRIBED: _ClassVar[OrderNotification.NotificationType]
        HEARTBEAT: _ClassVar[OrderNotification.NotificationType]
        ORDER_CREATED: _ClassVar[OrderNotification.NotificationType]
        ORDER_UPDATED: _ClassVar[OrderNotification.NotificationType]
        ORDER_DELETED: _ClassVar[OrderNotification.NotificationType]
        ORDER_FILLED: _ClassVar[OrderNotification.NotificationType]
    UNKNOWN: OrderNotification.NotificationType
    SUBSCRIBED: OrderNotification.NotificationType
    HEARTBEAT: OrderNotification.NotificationType
    ORDER_CREATED: OrderNotification.NotificationType
    ORDER_UPDATED: OrderNotification.NotificationType
    ORDER_DELETED: OrderNotification.NotificationType
    ORDER_FILLED: OrderNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    ORDER_FIELD_NUMBER: _ClassVar[int]
    notification_type: OrderNotification.NotificationType
    timestamp: int
    order_id: int
    login: int
    symbol: str
    message: str
    order: _common_pb2.MTOrder
    def __init__(self, notification_type: _Optional[_Union[OrderNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., order_id: _Optional[int] = ..., login: _Optional[int] = ..., symbol: _Optional[str] = ..., message: _Optional[str] = ..., order: _Optional[_Union[_common_pb2.MTOrder, _Mapping]] = ...) -> None: ...

class SubscribeDealNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class DealNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "deal_id", "order_id", "login", "symbol", "message", "deal")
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
    DEAL_ID_FIELD_NUMBER: _ClassVar[int]
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DEAL_FIELD_NUMBER: _ClassVar[int]
    notification_type: DealNotification.NotificationType
    timestamp: int
    deal_id: int
    order_id: int
    login: int
    symbol: str
    message: str
    deal: _common_pb2.MTDeal
    def __init__(self, notification_type: _Optional[_Union[DealNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., deal_id: _Optional[int] = ..., order_id: _Optional[int] = ..., login: _Optional[int] = ..., symbol: _Optional[str] = ..., message: _Optional[str] = ..., deal: _Optional[_Union[_common_pb2.MTDeal, _Mapping]] = ...) -> None: ...

class SubscribePositionNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class PositionNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "position_id", "login", "symbol", "message", "position")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[PositionNotification.NotificationType]
        SUBSCRIBED: _ClassVar[PositionNotification.NotificationType]
        HEARTBEAT: _ClassVar[PositionNotification.NotificationType]
        POSITION_OPEN: _ClassVar[PositionNotification.NotificationType]
        POSITION_UPDATE: _ClassVar[PositionNotification.NotificationType]
        POSITION_CLOSE: _ClassVar[PositionNotification.NotificationType]
    UNKNOWN: PositionNotification.NotificationType
    SUBSCRIBED: PositionNotification.NotificationType
    HEARTBEAT: PositionNotification.NotificationType
    POSITION_OPEN: PositionNotification.NotificationType
    POSITION_UPDATE: PositionNotification.NotificationType
    POSITION_CLOSE: PositionNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    POSITION_ID_FIELD_NUMBER: _ClassVar[int]
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    POSITION_FIELD_NUMBER: _ClassVar[int]
    notification_type: PositionNotification.NotificationType
    timestamp: int
    position_id: int
    login: int
    symbol: str
    message: str
    position: _common_pb2.MTPosition
    def __init__(self, notification_type: _Optional[_Union[PositionNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., position_id: _Optional[int] = ..., login: _Optional[int] = ..., symbol: _Optional[str] = ..., message: _Optional[str] = ..., position: _Optional[_Union[_common_pb2.MTPosition, _Mapping]] = ...) -> None: ...

class SubscribeMarginCallNotificationsRequest(_message.Message):
    __slots__ = ("login",)
    LOGIN_FIELD_NUMBER: _ClassVar[int]
    login: int
    def __init__(self, login: _Optional[int] = ...) -> None: ...

class MarginCallNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "login", "margin_level", "equity", "margin", "free_margin", "message", "data_json")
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
    FREE_MARGIN_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DATA_JSON_FIELD_NUMBER: _ClassVar[int]
    notification_type: MarginCallNotification.NotificationType
    timestamp: int
    login: int
    margin_level: float
    equity: float
    margin: float
    free_margin: float
    message: str
    data_json: str
    def __init__(self, notification_type: _Optional[_Union[MarginCallNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., login: _Optional[int] = ..., margin_level: _Optional[float] = ..., equity: _Optional[float] = ..., margin: _Optional[float] = ..., free_margin: _Optional[float] = ..., message: _Optional[str] = ..., data_json: _Optional[str] = ...) -> None: ...

class SubscribeConfigNotificationsRequest(_message.Message):
    __slots__ = ("config_types",)
    CONFIG_TYPES_FIELD_NUMBER: _ClassVar[int]
    config_types: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, config_types: _Optional[_Iterable[str]] = ...) -> None: ...

class ConfigNotification(_message.Message):
    __slots__ = ("notification_type", "timestamp", "config_type", "message", "data_json")
    class NotificationType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        UNKNOWN: _ClassVar[ConfigNotification.NotificationType]
        SUBSCRIBED: _ClassVar[ConfigNotification.NotificationType]
        HEARTBEAT: _ClassVar[ConfigNotification.NotificationType]
        USER_CREATED: _ClassVar[ConfigNotification.NotificationType]
        USER_UPDATED: _ClassVar[ConfigNotification.NotificationType]
        USER_DELETED: _ClassVar[ConfigNotification.NotificationType]
        GROUP_UPDATED: _ClassVar[ConfigNotification.NotificationType]
        SYMBOL_UPDATED: _ClassVar[ConfigNotification.NotificationType]
        CONFIG_UPDATED: _ClassVar[ConfigNotification.NotificationType]
    UNKNOWN: ConfigNotification.NotificationType
    SUBSCRIBED: ConfigNotification.NotificationType
    HEARTBEAT: ConfigNotification.NotificationType
    USER_CREATED: ConfigNotification.NotificationType
    USER_UPDATED: ConfigNotification.NotificationType
    USER_DELETED: ConfigNotification.NotificationType
    GROUP_UPDATED: ConfigNotification.NotificationType
    SYMBOL_UPDATED: ConfigNotification.NotificationType
    CONFIG_UPDATED: ConfigNotification.NotificationType
    NOTIFICATION_TYPE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    CONFIG_TYPE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DATA_JSON_FIELD_NUMBER: _ClassVar[int]
    notification_type: ConfigNotification.NotificationType
    timestamp: int
    config_type: str
    message: str
    data_json: str
    def __init__(self, notification_type: _Optional[_Union[ConfigNotification.NotificationType, str]] = ..., timestamp: _Optional[int] = ..., config_type: _Optional[str] = ..., message: _Optional[str] = ..., data_json: _Optional[str] = ...) -> None: ...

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
