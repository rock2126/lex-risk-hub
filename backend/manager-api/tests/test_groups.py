#!/usr/bin/env python
"""测试 MT5 GetAllGroups API"""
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

# 测试 GetUsersTotal 确认服务正常
print('\nTesting GetUsersTotal:')
try:
    resp = stub.GetUsersTotal(pb2.GetUsersTotalRequest(), timeout=10)
    print(f'  Total users: {resp.total}')
except Exception as e:
    print(f'  ERROR: {e}')

# 测试 GetAllSymbols
print('\nTesting GetAllSymbols:')
try:
    resp = stub.GetAllSymbols(pb2.GetAllSymbolsRequest(), timeout=30)
    print(f'  ret_code: {resp.ret_code}')
    print(f'  symbols count: {len(resp.result.data) if resp.result else 0}')
    if resp.result and resp.result.data:
        print('  First 3 symbols:')
        for s in resp.result.data[:3]:
            print(f'    - {s.symbol}')
except Exception as e:
    print(f'  ERROR: {e}')

# 测试通过 GetUsersFromGroup 间接获取 group 信息（先运行以获取 group 名称）
print('\nTesting GetUsersFromGroup to find group names:')
found_groups = []
test_groups = ['real\\*', 'demo\\*', '*']
for g in test_groups:
    try:
        resp = stub.GetUsersFromGroup(pb2.GetUsersFromGroupRequest(group=g), timeout=10)
        print(f'  Group "{g}": ret_code={resp.ret_code}, users={len(resp.result.data) if resp.result else 0}')
        # 收集用户的 Group 属性（如果有的话）
        if resp.result and resp.result.data:
            for u in resp.result.data[:10]:  # 只取前10个
                if hasattr(u, 'group') and u.group and u.group not in found_groups:
                    found_groups.append(u.group)
    except Exception as e:
        print(f'  Group "{g}": ERROR - {e}')

print(f'\n  Found group names from users: {found_groups}')

# 测试 GetAllGroups
print('\nTesting GetAllGroups:')
try:
    req = pb2.GetAllGroupsRequest()
    resp = stub.GetAllGroups(req, timeout=30)
    print(f'  ret_code: {resp.ret_code}')
    print(f'  ret_msg: {resp.ret_msg}')
    print(f'  groups count: {len(resp.result.data)}')
    
    if resp.result.data:
        print('\n  First 10 groups:')
        for g in resp.result.data[:10]:
            print(f'    - {g.group}: currency={g.currency}, description={g.description}')
    else:
        print('  No groups returned!')
except Exception as e:
    print(f'  ERROR: {e}')

channel.close()
print('\nDone!')
