#!/usr/bin/env python
"""测试 MarginCall 通知订阅 - 连接 mt-manager-api 订阅 Margin Call 流"""
import grpc
import sys
import time
import threading
sys.path.insert(0, 'server')
from pb2 import mt5_service_pb2_grpc
import pb2

# MT5 Manager API 地址
HOST = '127.0.0.1:9001'

def subscribe_margin_call(login=0, timeout=60):
    """订阅 MarginCall 通知流
    
    Args:
        login: 指定账户 (0=所有账户)
        timeout: 订阅超时时间(秒)
    """
    print(f'Connecting to {HOST}...')
    
    channel = grpc.insecure_channel(HOST)
    try:
        grpc.channel_ready_future(channel).result(timeout=10)
        print('Connected!')
    except Exception as e:
        print(f'Connection failed: {e}')
        return
    
    # 使用 MT5ManagerStub 而不是 NotificationServiceStub
    stub = mt5_service_pb2_grpc.MT5ManagerStub(channel)
    
    print(f'\nSubscribing to MarginCall notifications (login={login}, timeout={timeout}s)...')
    print('Waiting for notifications... (Press Ctrl+C to stop)\n')
    
    try:
        req = pb2.SubscribeMarginCallNotificationsRequest(login=login)
        stream = stub.SubscribeMarginCallNotifications(req, timeout=timeout)
        
        for notification in stream:
            notification_type = pb2.MarginCallNotification.NotificationType.Name(notification.notification_type)
            
            if notification.notification_type == pb2.MarginCallNotification.HEARTBEAT:
                print(f'[HEARTBEAT] ts={notification.timestamp}')
            elif notification.notification_type == pb2.MarginCallNotification.SUBSCRIBED:
                print(f'[SUBSCRIBED] Successfully subscribed to MarginCall notifications')
            elif notification.notification_type == pb2.MarginCallNotification.MARGIN_CALL:
                print(f'[MARGIN_CALL] login={notification.login}, marginLevel={notification.margin_level:.2f}%, '
                      f'equity={notification.equity:.2f}, margin={notification.margin:.2f}, '
                      f'freeMargin={notification.free_margin:.2f}')
                print(f'              message: {notification.message}')
            elif notification.notification_type == pb2.MarginCallNotification.STOP_OUT:
                print(f'[STOP_OUT] login={notification.login}, marginLevel={notification.margin_level:.2f}%, '
                      f'equity={notification.equity:.2f}, margin={notification.margin:.2f}')
                print(f'           dataJson: {notification.data_json}')
            else:
                print(f'[{notification_type}] {notification}')
                
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            print(f'\nTimeout after {timeout}s - no MarginCall notifications received')
        else:
            print(f'\ngRPC error: {e.code()} - {e.details()}')
    except KeyboardInterrupt:
        print('\n\nStopped by user')
    finally:
        channel.close()
        print('Connection closed')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Subscribe to MT5 MarginCall notifications')
    parser.add_argument('-l', '--login', type=int, default=0, help='Login to filter (0=all)')
    parser.add_argument('-t', '--timeout', type=int, default=300, help='Timeout in seconds')
    args = parser.parse_args()
    
    subscribe_margin_call(login=args.login, timeout=args.timeout)
