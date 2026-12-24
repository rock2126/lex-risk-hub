import json
import logging
import threading
import time
import uuid
from typing import Optional, Callable, Dict, Any, Set, Protocol, TYPE_CHECKING

import grpc
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from connection_pool import MT5ConnectionPool

logger = logging.getLogger(__name__)

try:
    from pumping import PumpingManager, EventType
    PUMPING_AVAILABLE = True
except ImportError:
    PUMPING_AVAILABLE = False
    logger.warning("Pumping module not available")


if TYPE_CHECKING:
    from mq_manager import MQManager


class WebSocketManager(Protocol):
    def broadcast(self, notification_type: str, data: dict, user_id: int | None) -> None: ...


class NotificationService(BaseService, rpc.MT5ManagerServicer):

    METHODS = [
        "SubscribeOrderNotifications",
        "SubscribeDealNotifications",
        "SubscribePositionNotifications",
        "SubscribeMarginCallNotifications",
        "SubscribeUserNotifications",
        "StreamEvents",
    ]

    STREAM_TIMEOUT = 1.0
    HEARTBEAT_INTERVAL = 10.0

    def __init__(
        self,
        pool: MT5ConnectionPool,
        pumping_manager: Optional['PumpingManager'] = None,
        notification_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        websocket_manager: Optional['WebSocketManager'] = None,
        mq_manager: Optional['MQManager'] = None,
    ):
        super().__init__(pool)
        self.pumping_manager = pumping_manager
        self.notification_callback = notification_callback
        self.websocket_manager = websocket_manager
        self.mq_manager = mq_manager

        self._active_streams: Set[str] = set()
        self._stream_lock = threading.Lock()

        pumping_status = "enabled" if pumping_manager else "disabled"
        ws_status = "enabled" if websocket_manager else "disabled"
        mq_status = "enabled" if mq_manager else "disabled"
        logger.info("NotificationService initialized with %d methods, pumping=%s, websocket=%s, mq=%s",
                    len(self.METHODS), pumping_status, ws_status, mq_status)

    def _register_stream(self, stream_id: str) -> bool:
        with self._stream_lock:
            if stream_id in self._active_streams:
                logger.warning("Stream %s already registered", stream_id)
                return False

            self._active_streams.add(stream_id)
            count = len(self._active_streams)
            if count > 50:
                logger.warning(
                    "High stream count: %d active streams (stream_id=%s). "
                    "Each stream occupies 1 gRPC worker thread!",
                    count, stream_id
                )
            else:
                logger.info("Registered stream: %s (total: %d)", stream_id, count)
            return True

    def _unregister_stream(self, stream_id: str):
        with self._stream_lock:
            if stream_id in self._active_streams:
                self._active_streams.remove(stream_id)
                logger.info("Unregistered stream: %s (remaining: %d)",
                            stream_id, len(self._active_streams))

    def get_active_stream_count(self) -> int:
        with self._stream_lock:
            return len(self._active_streams)

    def _send_notification(self, notification_type: str, data: Dict[str, Any]):
        try:
            if self.notification_callback:
                self.notification_callback(notification_type, data)

            if self.websocket_manager:
                user_id = data.get('user_id') or data.get('login')
                self.websocket_manager.broadcast(notification_type, data, user_id)

            if self.mq_manager:
                user_id = data.get('user_id') or data.get('login')
                self.mq_manager.publish(notification_type, data, user_id)

            if not self.notification_callback and not self.websocket_manager and not self.mq_manager:
                logger.debug("Notification [%s]: %s", notification_type, json.dumps(data))

        except Exception as e:
            logger.error("Failed to send notification: %s", e, exc_info=True)

    def SubscribeOrderNotifications(self, request, context):
        stream_id = f"order_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to order notifications: login=%s, stream_id=%s",
                    request.login, stream_id)

        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return

        subscriber_id = None
        try:
            yield pb.OrderNotification(
                notification_type=pb.OrderNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )

            last_heartbeat = time.time()

            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [
                    EventType.ORDER_ADD,
                    EventType.ORDER_UPDATE,
                    EventType.ORDER_DELETE,
                ]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)

            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT, max_events=500
                            ):
                                if not context.is_active():
                                    return
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return

                                if event.event_type == EventType.HEARTBEAT:
                                    break

                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_order_event_to_notification(event)
                                    last_heartbeat = time.time()
                        except Exception as e:
                            logger.debug("Get event error: %s", e)

                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.OrderNotification(
                            notification_type=pb.OrderNotification.NotificationType.HEARTBEAT,
                            timestamp=int(time.time() * 1000),
                            message="heartbeat",
                        )
                        last_heartbeat = time.time()

                    if not subscriber_id:
                        time.sleep(0.1)

                except Exception as e:
                    logger.error("Order event processing error: %s", e, exc_info=True)

        except Exception as e:
            logger.error("Order notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Order notification stream closed: %s", stream_id)

    def SubscribeDealNotifications(self, request, context):
        stream_id = f"deal_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to deal notifications: login=%s, stream_id=%s",
                    request.login, stream_id)

        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return

        subscriber_id = None
        try:
            yield pb.DealNotification(
                notification_type=pb.DealNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )

            last_heartbeat = time.time()

            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [EventType.DEAL_ADD]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)

            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT, max_events=500
                            ):
                                if not context.is_active():
                                    return
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return

                                if event.event_type == EventType.HEARTBEAT:
                                    break

                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_deal_event_to_notification(event)
                                    last_heartbeat = time.time()
                        except Exception as e:
                            logger.debug("Get event error: %s", e)

                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.DealNotification(
                            notification_type=pb.DealNotification.NotificationType.HEARTBEAT,
                            timestamp=int(time.time() * 1000),
                            message="heartbeat",
                        )
                        last_heartbeat = time.time()

                    if not subscriber_id:
                        time.sleep(0.1)

                except Exception as e:
                    logger.error("Deal event processing error: %s", e, exc_info=True)

        except Exception as e:
            logger.error("Deal notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Deal notification stream closed: %s", stream_id)

    def SubscribePositionNotifications(self, request, context):
        stream_id = f"position_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to position notifications: login=%s, stream_id=%s",
                    request.login, stream_id)

        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return

        subscriber_id = None
        try:
            yield pb.PositionNotification(
                notification_type=pb.PositionNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )

            last_heartbeat = time.time()

            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [
                    EventType.POSITION_ADD,
                    EventType.POSITION_UPDATE,
                    EventType.POSITION_DELETE,
                ]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)

            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT, max_events=500
                            ):
                                if not context.is_active():
                                    return
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return

                                if event.event_type == EventType.HEARTBEAT:
                                    break

                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_position_event_to_notification(event)
                                    last_heartbeat = time.time()
                        except Exception as e:
                            logger.debug("Get event error: %s", e)

                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.PositionNotification(
                            notification_type=pb.PositionNotification.NotificationType.HEARTBEAT,
                            timestamp=int(time.time() * 1000),
                            message="heartbeat",
                        )
                        last_heartbeat = time.time()

                    if not subscriber_id:
                        time.sleep(0.1)

                except Exception as e:
                    logger.error("Position event processing error: %s", e, exc_info=True)

        except Exception as e:
            logger.error("Position notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Position notification stream closed: %s", stream_id)

    def SubscribeMarginCallNotifications(self, request, context):
        stream_id = f"margin_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to margin call notifications: login=%s, stream_id=%s",
                    request.login, stream_id)

        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return

        subscriber_id = None
        try:
            yield pb.MarginCallNotification(
                notification_type=pb.MarginCallNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )

            last_heartbeat = time.time()

            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [
                    EventType.MARGIN_CALL,
                    EventType.STOP_OUT,
                ]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)

            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT, max_events=500
                            ):
                                if not context.is_active():
                                    return
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream margin_%s received UNSUBSCRIBED, exiting", request.login)
                                    return

                                if event.event_type == EventType.HEARTBEAT:
                                    break

                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_margin_event_to_notification(event)
                                    last_heartbeat = time.time()
                        except Exception as e:
                            logger.debug("Get event error: %s", e)

                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.MarginCallNotification(
                            notification_type=pb.MarginCallNotification.NotificationType.HEARTBEAT,
                            timestamp=int(time.time() * 1000),
                            message="heartbeat",
                        )
                        last_heartbeat = time.time()

                    if not subscriber_id:
                        time.sleep(0.1)

                except Exception as e:
                    logger.error("Margin call event processing error: %s", e, exc_info=True)

        except Exception as e:
            logger.error("Margin call notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Margin call notification stream closed: %s", stream_id)

    def SubscribeUserNotifications(self, request, context):
        stream_id = f"user_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to user notifications: stream_id=%s", stream_id)

        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return

        subscriber_id = None
        try:
            yield pb.UserNotification(
                notification_type=pb.UserNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )

            last_heartbeat = time.time()

            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = list(request.event_types) if getattr(request, 'event_types', None) else [
                    EventType.USER_ADD,
                    EventType.USER_UPDATE,
                    EventType.USER_DELETE,
                ]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)

            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT, max_events=500
                            ):
                                if not context.is_active():
                                    return
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return

                                if event.event_type == EventType.HEARTBEAT:
                                    break

                                yield self._convert_user_event_to_notification(event)
                                last_heartbeat = time.time()
                        except Exception as e:
                            logger.debug("Get event error: %s", e)

                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.UserNotification(
                            notification_type=pb.UserNotification.NotificationType.HEARTBEAT,
                            timestamp=int(time.time() * 1000),
                            message="heartbeat",
                        )
                        last_heartbeat = time.time()

                    if not subscriber_id:
                        time.sleep(0.1)

                except Exception as e:
                    logger.error("User event processing error: %s", e, exc_info=True)

        except Exception as e:
            logger.error("User notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("User notification stream closed: %s", stream_id)

    def _convert_order_event_to_notification(self, event) -> pb.OrderNotification:
        notification_type_map = {
            EventType.ORDER_ADD: pb.OrderNotification.NotificationType.ORDER_ADD,
            EventType.ORDER_UPDATE: pb.OrderNotification.NotificationType.ORDER_UPDATE,
            EventType.ORDER_DELETE: pb.OrderNotification.NotificationType.ORDER_DELETE,
        }
        data = event.data or {}
        order_ticket = int(data.get('order_ticket', 0))
        login = int(data.get('login', 0))
        symbol = str(data.get('symbol', ''))

        order = pb.MTOrder(
            order=order_ticket,
            login=login,
            symbol=symbol,
            type=str(data.get('type', '')),
            type_fill=str(data.get('type_fill', '')),
            type_time=str(data.get('type_time', '')),
            volume_initial=int(data.get('volume_initial', 0)),
            volume_current=int(data.get('volume_current', 0)),
            volume_initial_ext=int(data.get('volume_initial_ext', 0)),
            volume_current_ext=int(data.get('volume_current_ext', 0)),
            volume_initial_lots=float(data.get('volume_initial_lots', 0.0)),
            volume_current_lots=float(data.get('volume_current_lots', 0.0)),
            price_order=float(data.get('price_order', 0.0)),
            price_trigger=float(data.get('price_trigger', 0.0)),
            price_current=float(data.get('price_current', 0.0)),
            price_sl=float(data.get('price_sl', 0.0)),
            price_tp=float(data.get('price_tp', 0.0)),
            state=str(data.get('state', '')),
            time_setup=int(data.get('time_setup', 0)),
            time_setup_msc=int(data.get('time_setup_msc', 0)),
            time_expiration=int(data.get('time_expiration', 0)),
            time_done=int(data.get('time_done', 0)),
            time_done_msc=int(data.get('time_done_msc', 0)),
            digits=int(data.get('digits', 0)),
            digits_currency=int(data.get('digits_currency', 0)),
            contract_size=float(data.get('contract_size', 0.0)),
            dealer=int(data.get('dealer', 0)),
            reason=str(data.get('reason', '')),
            expert_id=int(data.get('expert_id', 0)),
            external_id=str(data.get('external_id', '')),
            rate_margin=float(data.get('rate_margin', 0.0)),
            comment=str(data.get('comment', '')),
            position_id=int(data.get('position_id', 0)),
            position_by_id=int(data.get('position_by_id', 0)),
        )

        return pb.OrderNotification(
            notification_type=notification_type_map.get(
                event.event_type,
                pb.OrderNotification.NotificationType.ORDER_UPDATE,
            ),
            timestamp=event.timestamp,
            order_ticket=order_ticket,
            login=login,
            symbol=symbol,
            message=f"{event.event_type}: {symbol}",
            order=order,
        )

    def _convert_user_event_to_notification(self, event) -> pb.UserNotification:
        notification_type_map = {
            EventType.USER_ADD: pb.UserNotification.NotificationType.USER_ADD,
            EventType.USER_UPDATE: pb.UserNotification.NotificationType.USER_UPDATE,
            EventType.USER_DELETE: pb.UserNotification.NotificationType.USER_DELETE,
        }

        return pb.UserNotification(
            notification_type=notification_type_map.get(
                event.event_type,
                pb.UserNotification.NotificationType.USER_UPDATE,
            ),
            timestamp=event.timestamp,
            event_type=event.event_type,
            message=f"{event.event_type}: {event.data}",
            data_json=json.dumps(event.data) if event.data else "",
        )

    def _convert_deal_event_to_notification(self, event) -> pb.DealNotification:
        data = event.data or {}
        deal_ticket = int(data.get('deal_ticket', 0))
        order_ticket = int(data.get('order_ticket', 0))

        deal = pb.MTDeal(
            deal=deal_ticket,
            order=order_ticket,
            login=int(data.get('login', 0)),
            symbol=str(data.get('symbol', '')),
            action=str(data.get('action', 0)),
            entry=str(data.get('entry', 0)),
            volume=int(data.get('volume', 0)),
            volume_ext=int(data.get('volume_ext', 0)),
            volume_closed_ext=int(data.get('volume_closed_ext', 0)),
            volume_lots=float(data.get('volume_lots', 0.0)),
            volume_closed_lots=float(data.get('volume_closed_lots', 0.0)),
            price=float(data.get('price', 0.0)),
            profit=float(data.get('profit', 0.0)),
            storage=float(data.get('storage', 0.0)),
            commission=float(data.get('commission', 0.0)),
            fee=float(data.get('fee', 0.0)),
            time=int(data.get('time', 0)),
            time_msc=int(data.get('time_msc', 0)),
            position_id=int(data.get('position_id', 0)),
            reason=int(data.get('reason', 0)),
            comment=str(data.get('comment', '')),
        )

        return pb.DealNotification(
            notification_type=pb.DealNotification.NotificationType.DEAL_ADD,
            timestamp=event.timestamp,
            deal_ticket=deal_ticket,
            order_ticket=order_ticket,
            login=int(data.get('login', 0)),
            symbol=str(data.get('symbol', '')),
            message=f"deal.add: {data.get('symbol', '')}",
            deal=deal,
        )

    def _convert_position_event_to_notification(self, event) -> pb.PositionNotification:
        notification_type_map = {
            EventType.POSITION_ADD: pb.PositionNotification.NotificationType.POSITION_ADD,
            EventType.POSITION_UPDATE: pb.PositionNotification.NotificationType.POSITION_UPDATE,
            EventType.POSITION_DELETE: pb.PositionNotification.NotificationType.POSITION_DELETE,
        }

        data = event.data or {}
        position_ticket = int(data.get('position_ticket', 0))

        position = pb.MTPosition(
            position=position_ticket,
            login=int(data.get('login', 0)),
            symbol=str(data.get('symbol', '')),
            action=str(data.get('action', 0)),
            volume_ext=int(data.get('volume_ext', 0)),
            volume_lots=float(data.get('volume_lots', 0.0)),
            price_open=float(data.get('price_open', 0.0)),
            price_current=float(data.get('price_current', 0.0)),
            price_sl=float(data.get('price_sl', 0.0)),
            price_tp=float(data.get('price_tp', 0.0)),
            profit=float(data.get('profit', 0.0)),
            storage=float(data.get('storage', 0.0)),
            time_create=int(data.get('time_create', 0)),
            time_create_msc=int(data.get('time_create_msc', 0)),
            time_update=int(data.get('time_update', 0)),
            time_update_msc=int(data.get('time_update_msc', 0)),
            digits=int(data.get('digits', 0)),
            digits_currency=int(data.get('digits_currency', 0)),
            reason=int(data.get('reason', 0)),
            comment=str(data.get('comment', '')),
        )

        return pb.PositionNotification(
            notification_type=notification_type_map.get(
                event.event_type,
                pb.PositionNotification.NotificationType.POSITION_UPDATE,
            ),
            timestamp=event.timestamp,
            position_ticket=position_ticket,
            login=int(data.get('login', 0)),
            symbol=str(data.get('symbol', '')),
            message=f"{event.event_type}: {data.get('symbol', '')}",
            position=position,
        )

    def _convert_margin_event_to_notification(self, event) -> pb.MarginCallNotification:
        notification_type_map = {
            EventType.MARGIN_CALL: pb.MarginCallNotification.NotificationType.MARGIN_CALL,
            EventType.STOP_OUT: pb.MarginCallNotification.NotificationType.STOP_OUT,
        }
        data = event.data or {}

        return pb.MarginCallNotification(
            notification_type=notification_type_map.get(
                event.event_type,
                pb.MarginCallNotification.NotificationType.MARGIN_CALL,
            ),
            timestamp=event.timestamp,
            login=int(data.get('login', 0)),
            margin_level=float(data.get('margin_level', 0.0)),
            equity=float(data.get('equity', 0.0)),
            margin=float(data.get('margin', 0.0)),
            margin_free=float(data.get('margin_free', 0.0)),
            message=f"{event.event_type}: margin_level={data.get('margin_level', 0)}%",
            data_json=json.dumps(data) if data else "",
        )

    def StreamEvents(self, request, context):
        logger.info("StreamEvents request: event_types=%s, symbols=%s",
                    request.event_types, request.symbols)

        if not self.pumping_manager or not PUMPING_AVAILABLE:
            logger.error("PumpingManager not initialized")
            context.set_code(grpc.StatusCode.UNAVAILABLE)
            context.set_details("Real-time streaming not enabled")
            return

        stream_id = f"events_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return

        event_types = list(request.event_types) if request.event_types else None
        symbols_filter = set(request.symbols) if getattr(request, "symbols", None) else None
        subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types=event_types)

        try:
            while context.is_active():
                for event in self.pumping_manager.dispatcher.get_events(
                    subscriber_id, timeout=5.0, max_events=500
                ):
                    if not context.is_active():
                        logger.info("Client disconnected, stopping stream for subscriber %s", subscriber_id)
                        return

                    if event.event_type == EventType.UNSUBSCRIBED:
                        logger.info("StreamEvents %s received UNSUBSCRIBED, exiting", stream_id)
                        return

                    if symbols_filter and event.event_type != EventType.HEARTBEAT:
                        sym = event.data.get("symbol", "") if isinstance(event.data, dict) else ""
                        if sym and sym not in symbols_filter:
                            continue

                    yield pb.PumpingEvent(
                        event_id=event.event_id,
                        event_type=event.event_type,
                        timestamp=event.timestamp,
                        data_json=event.to_json(),
                    )

                    if event.event_type == EventType.HEARTBEAT:
                        break

        except Exception as e:
            logger.exception("StreamEvents error: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Stream error: {str(e)}")
        finally:
            self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("StreamEvents ended for subscriber %s", subscriber_id)
