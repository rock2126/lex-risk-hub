"""MT5 通知服务

通过 Pumping 实时监听 MT5 事件并推送通知:
- 订单通知: 订单创建、修改、删除
- 配置通知: 账户创建、修改、删除
- 行情通知: 实时行情数据推送

特点:
- 使用 Pumping API 被动接收事件
- 只需 1 个 MT5 连接
- 支持多种通知渠道（WebSocket、消息队列等）
"""
import logging
import os
import time
import uuid
import json
import threading
from typing import Optional, Callable, Dict, Any, Set
from queue import Queue, Empty

import grpc
import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from connection_pool import MT5ConnectionPool

logger = logging.getLogger(__name__)

# 导入 Pumping 事件类型
try:
    from pumping import PumpingManager, EventType
    PUMPING_AVAILABLE = True
except ImportError:
    PUMPING_AVAILABLE = False
    logger.warning("Pumping module not available")


class NotificationService(BaseService, rpc.MT5ManagerServicer):
    """MT5 通知服务
    
    包含的方法:
    - SubscribeOrderNotifications: 订阅订单通知
    - SubscribeDealNotifications: 订阅成交通知
    - SubscribePositionNotifications: 订阅持仓通知
    - SubscribeMarginCallNotifications: 订阅 Margin Call 通知
    - SubscribeConfigNotifications: 订阅配置通知
    - StreamEvents: 通用事件流
    """
    
    METHODS = [
        "SubscribeOrderNotifications",
        "SubscribeDealNotifications",
        "SubscribePositionNotifications",
        "SubscribeMarginCallNotifications",
        "SubscribeConfigNotifications",
        "StreamEvents",
    ]
    
    # 流式连接超时配置
    STREAM_TIMEOUT = 1.0  # 队列获取超时（秒）
    HEARTBEAT_INTERVAL = 10.0  # 心跳间隔（秒），用于保活 gRPC stream
    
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
        
        # 流式连接管理（仅用于日志统计）
        self._active_streams: Set[str] = set()
        self._stream_lock = threading.Lock()
        
        pumping_status = "enabled" if pumping_manager else "disabled"
        ws_status = "enabled" if websocket_manager else "disabled"
        mq_status = "enabled" if mq_manager else "disabled"
        logger.info("NotificationService initialized with %d methods, pumping=%s, websocket=%s, mq=%s", 
                    len(self.METHODS), pumping_status, ws_status, mq_status)
    
    def _register_stream(self, stream_id: str) -> bool:
        """注册流式连接
        
        ⚠️ 注意：每个流式连接占用 1 个 gRPC worker 线程
        如果流连接数接近 GRPC_MAX_WORKERS，会导致服务僵死
        
        Returns:
            True: 注册成功
            False: 流已存在（重复注册）
        """
        with self._stream_lock:
            # 检查重复注册
            if stream_id in self._active_streams:
                logger.warning("Stream %s already registered", stream_id)
                return False
            
            self._active_streams.add(stream_id)
            count = len(self._active_streams)
            # 当流连接超过一定数量时发出警告
            if count > 50:
                logger.warning(
                    "⚠️ High stream count: %d active streams (stream_id=%s). "
                    "Each stream occupies 1 gRPC worker thread!",
                    count, stream_id
                )
            else:
                logger.info("Registered stream: %s (total: %d)", 
                            stream_id, count)
            return True
    
    def _unregister_stream(self, stream_id: str):
        """注销流式连接"""
        with self._stream_lock:
            if stream_id in self._active_streams:
                self._active_streams.remove(stream_id)
                logger.info("Unregistered stream: %s (remaining: %d)", 
                            stream_id, len(self._active_streams))
    
    def get_active_stream_count(self) -> int:
        """获取活跃流数量"""
        with self._stream_lock:
            return len(self._active_streams)
    
    def _send_notification(self, notification_type: str, data: Dict[str, Any]):
        """发送通知到外部系统（WebSocket、MQ 等）"""
        try:
            # 1. 调用回调函数（如果有）
            if self.notification_callback:
                self.notification_callback(notification_type, data)
            
            # 2. WebSocket 推送
            if self.websocket_manager:
                user_id = data.get('user_id') or data.get('login')
                self.websocket_manager.broadcast(notification_type, data, user_id)
            
            # 3. 消息队列推送
            if self.mq_manager:
                user_id = data.get('user_id') or data.get('login')
                self.mq_manager.publish(notification_type, data, user_id)
            
            # 4. 日志记录（调试用）
            if not self.notification_callback and not self.websocket_manager and not self.mq_manager:
                logger.debug("Notification [%s]: %s", notification_type, json.dumps(data))
                
        except Exception as e:
            logger.error("Failed to send notification: %s", e, exc_info=True)
    
    def SubscribeOrderNotifications(self, request, context):
        """订阅订单通知（流式响应）
        
        实时推送:
        - 订单创建
        - 订单修改
        - 订单删除

        """
        stream_id = f"order_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to order notifications: login=%s, stream_id=%s", 
                    request.login, stream_id)
        
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return
        
        try:
            # 发送初始确认消息
            yield pb.OrderNotification(
                notification_type=pb.OrderNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )
            
            last_heartbeat = time.time()
            
            # 订阅 Pumping 事件
            subscriber_id = None
            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [
                    EventType.ORDER_ADD,
                    EventType.ORDER_UPDATE, 
                    EventType.ORDER_DELETE,
                ]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)
            
            # 断连由 context.is_active() 检测，gRPC 自动感知客户端断开
            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT
                            ):
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return
                                
                                if event.event_type == EventType.HEARTBEAT:
                                    break
                                
                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_order_event_to_notification(event)
                                    last_heartbeat = time.time()
                                    break
                        except Exception as e:
                            logger.debug("Get event error: %s", e)
                    
                    # 发送心跳保活 gRPC stream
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
            # 取消订阅
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Order notification stream closed: %s", stream_id)
    
    def SubscribeDealNotifications(self, request, context):
        """订阅成交通知（流式响应）
        
        实时推送:
        - 成交记录

        防僵尸机制：心跳保活 + context.is_active() 检测客户端断开
        """
        stream_id = f"deal_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to deal notifications: login=%s, stream_id=%s", 
                    request.login, stream_id)
        
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return
        
        try:
            yield pb.DealNotification(
                notification_type=pb.DealNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )
            
            last_heartbeat = time.time()
            
            subscriber_id = None
            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [EventType.DEAL_ADD]
                subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types)
            
            while context.is_active():
                try:
                    if subscriber_id:
                        try:
                            for event in self.pumping_manager.dispatcher.get_events(
                                subscriber_id, timeout=self.STREAM_TIMEOUT
                            ):
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return
                                
                                if event.event_type == EventType.HEARTBEAT:
                                    break
                                
                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_deal_event_to_notification(event)
                                    last_heartbeat = time.time()
                                    break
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
        """订阅持仓通知（流式响应）
        
        实时推送:
        - 开仓
        - 持仓更新
        - 平仓

        防僵尸机制：心跳保活 + context.is_active() 检测客户端断开
        """
        stream_id = f"position_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to position notifications: login=%s, stream_id=%s", 
                    request.login, stream_id)
        
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return
        
        try:
            yield pb.PositionNotification(
                notification_type=pb.PositionNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )
            
            last_heartbeat = time.time()
            
            subscriber_id = None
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
                                subscriber_id, timeout=self.STREAM_TIMEOUT
                            ):
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return
                                
                                if event.event_type == EventType.HEARTBEAT:
                                    break
                                
                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_position_event_to_notification(event)
                                    last_heartbeat = time.time()
                                    break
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
        """订阅 Margin Call 通知（流式响应）
        
        实时推送:
        - Margin Call 警告
        - Stop Out 执行
        """
        stream_id = f"margin_{request.login}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to margin call notifications: login=%s, stream_id=%s", 
                    request.login, stream_id)
        
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return
        
        try:
            yield pb.MarginCallNotification(
                notification_type=pb.MarginCallNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )
            
            last_heartbeat = time.time()
            
            subscriber_id = None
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
                                subscriber_id, timeout=self.STREAM_TIMEOUT
                            ):
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream margin_%s received UNSUBSCRIBED, exiting", request.login)
                                    return
                                
                                if event.event_type == EventType.HEARTBEAT:
                                    break
                                
                                event_login = event.data.get('login', 0)
                                if request.login == 0 or event_login == request.login:
                                    yield self._convert_margin_event_to_notification(event)
                                    last_heartbeat = time.time()
                                    break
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
    
    def SubscribeConfigNotifications(self, request, context):
        """订阅配置通知（流式响应）
        
        实时推送:
        - 账户创建/修改/删除
        """
        stream_id = f"config_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
        logger.info("Client subscribed to config notifications: stream_id=%s", stream_id)
        
        if not self._register_stream(stream_id):
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "订阅已存在")
            return
        
        try:
            yield pb.ConfigNotification(
                notification_type=pb.ConfigNotification.NotificationType.SUBSCRIBED,
                timestamp=int(time.time() * 1000),
                message="订阅成功",
            )
            
            last_heartbeat = time.time()
            
            # 订阅配置事件（用户变更等）
            subscriber_id = None
            if self.pumping_manager and PUMPING_AVAILABLE:
                event_types = [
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
                                subscriber_id, timeout=self.STREAM_TIMEOUT
                            ):
                                if event.event_type == EventType.UNSUBSCRIBED:
                                    logger.info("Stream %s received UNSUBSCRIBED, exiting", stream_id)
                                    return
                                
                                if event.event_type == EventType.HEARTBEAT:
                                    break
                                
                                yield self._convert_config_event_to_notification(event)
                                last_heartbeat = time.time()
                                break
                        except Exception as e:
                            logger.debug("Get event error: %s", e)
                    
                    if time.time() - last_heartbeat > self.HEARTBEAT_INTERVAL:
                        yield pb.ConfigNotification(
                            notification_type=pb.ConfigNotification.NotificationType.HEARTBEAT,
                        )
                        last_heartbeat = time.time()
                    
                    if not subscriber_id:
                        time.sleep(0.1)
                    
                except Exception as e:
                    logger.error("Config event processing error: %s", e, exc_info=True)
                    
        except Exception as e:
            logger.error("Config notification stream error: %s", e, exc_info=True)
        finally:
            if subscriber_id and self.pumping_manager:
                self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            self._unregister_stream(stream_id)
            logger.info("Config notification stream closed: %s", stream_id)
    
    def _convert_order_event_to_notification(self, event) -> pb.OrderNotification:
        """转换订单事件为通知消息"""
        notification_type_map = {
            EventType.ORDER_ADD: pb.OrderNotification.NotificationType.ORDER_CREATED,
            EventType.ORDER_UPDATE: pb.OrderNotification.NotificationType.ORDER_UPDATED,
            EventType.ORDER_DELETE: pb.OrderNotification.NotificationType.ORDER_DELETED,
        }
        
        return pb.OrderNotification(
            notification_type=notification_type_map.get(
                event.event_type, 
                pb.OrderNotification.NotificationType.ORDER_UPDATED
            ),
            timestamp=event.timestamp,
            order_id=event.data.get('order_id', 0),
            login=event.data.get('login', 0),
            symbol=event.data.get('symbol', ''),
            message=f"{event.event_type}: {event.data.get('symbol', '')}",
        )
    
    def _convert_config_event_to_notification(self, event) -> pb.ConfigNotification:
        """转换配置事件为通知消息"""
        notification_type_map = {
            EventType.USER_ADD: pb.ConfigNotification.NotificationType.USER_CREATED,
            EventType.USER_UPDATE: pb.ConfigNotification.NotificationType.USER_UPDATED,
            EventType.USER_DELETE: pb.ConfigNotification.NotificationType.USER_DELETED,
        }
        
        return pb.ConfigNotification(
            notification_type=notification_type_map.get(
                event.event_type,
                pb.ConfigNotification.NotificationType.CONFIG_UPDATED
            ),
            timestamp=event.timestamp,
            config_type=event.event_type,
            message=f"{event.event_type}: {event.data}",
        )
    
    def _convert_deal_event_to_notification(self, event) -> pb.DealNotification:
        """转换成交事件为通知消息"""
        data = event.data or {}
        
        # 构建完整的 MTDeal 对象
        deal = pb.MTDeal(
            deal=data.get('deal_id', 0),
            order=data.get('order_id', 0),
            login=data.get('login', 0),
            symbol=data.get('symbol', ''),
            action=str(data.get('action', 0)),
            entry=str(data.get('entry', 0)),
            volume=data.get('volume', 0.0),
            volume_ext=data.get('volume_ext', 0),
            volume_closed_ext=data.get('volume_closed_ext', 0),
            volume_lots=data.get('volume_lots', data.get('volume', 0.0)),
            volume_closed_lots=data.get('volume_closed_lots', 0.0),
            price=data.get('price', 0.0),
            profit=data.get('profit', 0.0),
            storage=data.get('swap', 0.0),  # MT5 SDK 用 Storage 存储 swap
            commission=data.get('commission', 0.0),
            fee=data.get('fee', 0.0),
            time=data.get('time', 0),
            position_id=data.get('position_id', 0),
            reason=data.get('reason', 0),
            comment=data.get('comment', ''),
        )
        
        return pb.DealNotification(
            notification_type=pb.DealNotification.NotificationType.DEAL_ADD,
            timestamp=event.timestamp,
            deal_id=data.get('deal_id', 0),
            order_id=data.get('order_id', 0),
            login=data.get('login', 0),
            symbol=data.get('symbol', ''),
            message=f"deal.add: {data.get('symbol', '')}",
            deal=deal,
        )
    
    def _convert_position_event_to_notification(self, event) -> pb.PositionNotification:
        """转换持仓事件为通知消息"""
        notification_type_map = {
            EventType.POSITION_ADD: pb.PositionNotification.NotificationType.POSITION_OPEN,
            EventType.POSITION_UPDATE: pb.PositionNotification.NotificationType.POSITION_UPDATE,
            EventType.POSITION_DELETE: pb.PositionNotification.NotificationType.POSITION_CLOSE,
        }
        
        data = event.data or {}
        
        # 构建完整的 MTPosition 对象
        position = pb.MTPosition(
            position=data.get('position_id', 0),
            login=data.get('login', 0),
            symbol=data.get('symbol', ''),
            action=str(data.get('action', 0)),
            volume_lots=data.get('volume', 0.0),
            price_open=data.get('price_open', 0.0),
            price_current=data.get('price_current', 0.0),
            price_sl=data.get('price_sl', 0.0),
            price_tp=data.get('price_tp', 0.0),
            profit=data.get('profit', 0.0),
            storage=data.get('swap', 0.0),  # MT5 SDK 用 Storage 存储 swap
            time_create=data.get('time_create', 0),
            time_update=data.get('time_update', 0),
            digits=data.get('digits', 0),
            digits_currency=data.get('digits_currency', 0),
            reason=data.get('reason', 0),
            comment=data.get('comment', ''),
        )
        
        return pb.PositionNotification(
            notification_type=notification_type_map.get(
                event.event_type, 
                pb.PositionNotification.NotificationType.POSITION_UPDATE
            ),
            timestamp=event.timestamp,
            position_id=data.get('position_id', 0),
            login=data.get('login', 0),
            symbol=data.get('symbol', ''),
            message=f"{event.event_type}: {data.get('symbol', '')}",
            position=position,
        )
    
    def _convert_margin_event_to_notification(self, event) -> pb.MarginCallNotification:
        """转换 Margin Call 事件为通知消息"""
        notification_type_map = {
            EventType.MARGIN_CALL: pb.MarginCallNotification.NotificationType.MARGIN_CALL,
            EventType.STOP_OUT: pb.MarginCallNotification.NotificationType.STOP_OUT,
        }
        
        return pb.MarginCallNotification(
            notification_type=notification_type_map.get(
                event.event_type,
                pb.MarginCallNotification.NotificationType.MARGIN_CALL
            ),
            timestamp=event.timestamp,
            login=event.data.get('login', 0),
            margin_level=event.data.get('margin_level', 0.0),
            equity=event.data.get('equity', 0.0),
            margin=event.data.get('margin', 0.0),
            free_margin=event.data.get('free_margin', 0.0),
            message=f"{event.event_type}: margin_level={event.data.get('margin_level', 0)}%",
            data_json=json.dumps(event.data) if event.data else "",
        )

    def StreamEvents(self, request, context):
        """实时事件流推送
        
        通过 Pumping 模式推送实时市场数据和事件：
        - tick: 行情更新
        - order.add/update/delete: 订单变更
        - position.add/update/delete: 持仓变更
        - deal.add: 成交记录
        - user.add/update/delete: 用户变更
        
        Args:
            request: StreamEventsRequest
            context: gRPC context
            
        Yields:
            PumpingEvent: 实时事件
        """
        logger.info("StreamEvents request: event_types=%s, symbols=%s", 
                    request.event_types, request.symbols)
        
        if not self.pumping_manager or not PUMPING_AVAILABLE:
            logger.error("PumpingManager not initialized")
            context.set_code(grpc.StatusCode.UNAVAILABLE)
            context.set_details("Real-time streaming not enabled")
            return
        
        # 订阅事件
        event_types = list(request.event_types) if request.event_types else None
        subscriber_id = self.pumping_manager.dispatcher.subscribe(event_types=event_types)
        
        try:
            # 持续推送事件
            for event in self.pumping_manager.dispatcher.get_events(subscriber_id, timeout=5.0):
                # 检查客户端是否断开
                if context.is_active():
                    # 转换为 protobuf 消息
                    yield pb.PumpingEvent(
                        event_id=event.event_id,
                        event_type=event.event_type,
                        timestamp=event.timestamp,
                        data_json=event.to_json(),
                    )
                else:
                    logger.info("Client disconnected, stopping stream for subscriber %s", subscriber_id)
                    break
                    
        except Exception as e:
            logger.exception("StreamEvents error: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Stream error: {str(e)}")
        finally:
            # 取消订阅
            self.pumping_manager.dispatcher.unsubscribe(subscriber_id)
            logger.info("StreamEvents ended for subscriber %s", subscriber_id)
