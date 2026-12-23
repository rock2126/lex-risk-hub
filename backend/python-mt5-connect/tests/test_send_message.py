#!/usr/bin/env python
import grpc
import sys
import json

MESSAGE_HOST = 'localhost:9000'

from google.protobuf import descriptor_pb2

def send_message(user_id: int, code: str, params: dict, locale: str = "en-US"):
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
    
    params_json = json.dumps(params)
    
    try:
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
    print(f'\n=== Sending Margin_Call_Warning ===')
    print(f'user_id: {user_id}, margin_level: {margin_level}%')
    
    return send_message(
        user_id=user_id,
        code='Margin_Call_Warning',
        params={'MarginLevel': str(margin_level)}
    )


def test_stop_out_warning(user_id: int = 1, margin_level: float = 50.0):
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
