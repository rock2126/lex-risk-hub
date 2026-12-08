#!/usr/bin/env python
"""直接调用 message service 发送测试消息 - 模拟 Margin Call Warning"""
import grpc
import sys
import json

# Message Service gRPC 地址 (需要 port-forward)
# kubectl port-forward -n decodefx-api svc/message 9000:9000
MESSAGE_HOST = 'localhost:9000'

# 定义简单的 protobuf 消息 (避免依赖编译)
from google.protobuf import descriptor_pb2

# 直接构建 gRPC 请求
def send_message(user_id: int, code: str, params: dict, locale: str = "en-US"):
    """发送消息到 message service
    
    Args:
        user_id: 用户 ID
        code: 消息模板 code (如 Margin_Call_Warning)
        params: 消息参数 (如 {"MarginLevel": "85.5"})
        locale: 语言
    """
    import grpc
    from grpc._channel import _InactiveRpcError
    
    print(f'Connecting to {MESSAGE_HOST}...')
    
    channel = grpc.insecure_channel(MESSAGE_HOST)
    try:
        grpc.channel_ready_future(channel).result(timeout=5)
        print('Connected!')
    except Exception as e:
        print(f'Connection failed: {e}')
        print('\nMake sure to run: kubectl port-forward -n decodefx-api svc/message 9000:9000')
        return False
    
    # 使用反射或直接构建请求
    # message.service.v1.Message/SendMessage
    params_json = json.dumps(params)
    
    # 构建 protobuf 消息
    try:
        # 尝试导入生成的 pb2
        sys.path.insert(0, '../../decodefx-api/api/message/service/v1')
        from api_pb2 import SendMessageRequest
        from api_pb2_grpc import MessageStub
        
        stub = MessageStub(channel)
        req = SendMessageRequest(
            user_id=user_id,
            code=code,
            locale=locale,
            params=params_json
        )
        resp = stub.SendMessage(req, timeout=10)
        print(f'\nResponse: ret_code={resp.ret_code}, ret_msg={resp.ret_msg}')
        return resp.ret_code == 0
        
    except ImportError:
        # 如果没有生成的 pb2，使用 grpcurl
        print('\nNo generated pb2 found, using grpcurl instead...')
        import subprocess
        
        cmd = [
            'grpcurl', '-plaintext',
            '-d', json.dumps({
                'user_id': user_id,
                'code': code,
                'locale': locale,
                'params': params_json
            }),
            MESSAGE_HOST,
            'message.service.v1.Message/SendMessage'
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        print(f'stdout: {result.stdout}')
        if result.returncode != 0:
            print(f'stderr: {result.stderr}')
        return result.returncode == 0
    finally:
        channel.close()


def test_margin_call_warning(user_id: int = 1, margin_level: float = 85.5):
    """测试发送 Margin Call Warning 消息"""
    print(f'\n=== Sending Margin_Call_Warning ===')
    print(f'user_id: {user_id}, margin_level: {margin_level}%')
    
    return send_message(
        user_id=user_id,
        code='Margin_Call_Warning',
        params={'MarginLevel': str(margin_level)}
    )


def test_stop_out_warning(user_id: int = 1, margin_level: float = 50.0):
    """测试发送 Stop Out Warning 消息"""
    print(f'\n=== Sending Stop_Out_Warning ===')
    print(f'user_id: {user_id}, margin_level: {margin_level}%')
    
    return send_message(
        user_id=user_id,
        code='Stop_Out_Warning',
        params={'MarginLevel': str(margin_level)}
    )


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Send test messages to message service')
    parser.add_argument('-u', '--user-id', type=int, default=1, help='User ID')
    parser.add_argument('-t', '--type', choices=['margin_call', 'stop_out', 'custom'], 
                        default='margin_call', help='Message type')
    parser.add_argument('-c', '--code', type=str, help='Custom message code')
    parser.add_argument('-m', '--margin-level', type=float, default=85.5, help='Margin level %')
    parser.add_argument('-p', '--params', type=str, help='Custom params JSON')
    args = parser.parse_args()
    
    if args.type == 'margin_call':
        test_margin_call_warning(args.user_id, args.margin_level)
    elif args.type == 'stop_out':
        test_stop_out_warning(args.user_id, args.margin_level)
    elif args.type == 'custom' and args.code:
        params = json.loads(args.params) if args.params else {}
        send_message(args.user_id, args.code, params)
    else:
        print('Invalid arguments. Use -t margin_call/stop_out or -t custom -c CODE -p PARAMS')
