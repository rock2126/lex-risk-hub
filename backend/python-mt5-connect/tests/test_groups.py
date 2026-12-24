#!/usr/bin/env python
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

print('\nTesting GetUsersTotal:')
try:
    resp = stub.GetUsersTotal(pb2.GetUsersTotalRequest(), timeout=10)
    print(f'  Total users: {resp.result.total}')
except Exception as e:
    print(f'  ERROR: {e}')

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

print('\nTesting GetUsersByGroup to find group names:')
found_groups = []
test_groups = ['real\\*', 'demo\\*', '*']
for g in test_groups:
    try:
        resp = stub.GetUsersByGroup(pb2.GetUsersByGroupRequest(group=g), timeout=10)
        print(f'  Group "{g}": ret_code={resp.ret_code}, users={len(resp.result.data) if resp.result else 0}')
        if resp.result and resp.result.data:
            for u in resp.result.data[:10]:
                if hasattr(u, 'group') and u.group and u.group not in found_groups:
                    found_groups.append(u.group)
    except Exception as e:
        print(f'  Group "{g}": ERROR - {e}')

print(f'\n  Found group names from users: {found_groups}')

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
