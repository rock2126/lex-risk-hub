#!/usr/bin/env python
"""查询 MT5 服务器上实际存在的账户"""
import grpc
import sys
sys.path.insert(0, 'server')
from pb2 import mt5_service_pb2_grpc
import pb2

host = '127.0.0.1:9001'
print(f'Connecting to {host}...')

channel = grpc.insecure_channel(host)
grpc.channel_ready_future(channel).result(timeout=10)
print('Connected!')

stub = mt5_service_pb2_grpc.MT5ManagerStub(channel)

# 测试几个常见的账户范围
test_logins = [1000, 1001, 91000000, 91000001, 91000002]
print('\nTesting individual logins:')
for login in test_logins:
    try:
        req = pb2.GetUserRequest(login=login)
        resp = stub.GetUser(req, timeout=5)
        print(f'  {login}: ret_code={resp.ret_code} ({resp.ret_msg})')
    except Exception as e:
        print(f'  {login}: ERROR - {e}')

# 获取用户总数
print('\nGetting total users:')
try:
    req = pb2.GetUsersTotalRequest()
    resp = stub.GetUsersTotal(req, timeout=10)
    print(f'  Total users: {resp.total}')
except Exception as e:
    print(f'  ERROR: {e}')

channel.close()
print('\nDone!')
