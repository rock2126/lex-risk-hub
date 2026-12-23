#!/usr/bin/env python3

import os
import sys
import grpc
import time
import pytest
import concurrent.futures
from typing import List, Dict, Any

_server_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server')
_pb2_dir = os.path.join(_server_dir, 'pb2')
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)
if _pb2_dir not in sys.path:
    sys.path.insert(0, _pb2_dir)

from pb2 import async_trade_pb2
from pb2 import mt5_service_pb2_grpc as rpc
from pb2 import trade_pb2
from pb2 import query_pb2


def create_test_positions(grpc_stub: rpc.MT5ManagerStub, login: int, count: int = 3, symbol: str = "EURUSD") -> List[int]:
    position_tickets = []
    
    for i in range(count):
        order_type = "BUY" if i % 2 == 0 else "SELL"
        
        request = trade_pb2.SendOrderRequest(
            login=login,
            symbol=symbol,
            volume=0.01,
            type=order_type,
            price=0.0,
            sl=0.0,
            tp=0.0,
            comment=f"BatchClose test {i+1}"
        )
        
        try:
            response = grpc_stub.SendOrder(request, timeout=30)
            if response.ret_code == 0 and hasattr(response, 'result'):
                ticket = response.result.order_id
                if ticket:
                    position_tickets.append(ticket)
                    print(f"   ✅ 创建持仓 #{i+1}: ticket={ticket}, type={order_type}")
                else:
                    print(f"   ⚠️ 订单 #{i+1} 已成交但未返回 ticket")
            else:
                print(f"   ❌ 创建持仓 #{i+1} 失败: {response.ret_msg}")
        except Exception as e:
            print(f"   ❌ 创建持仓 #{i+1} 异常: {e}")
        
        time.sleep(0.5)
    
    if position_tickets:
        print(f"   ⏳ 等待 MT5 处理完成...")
        time.sleep(1)
    
    return position_tickets


def get_open_positions(grpc_stub: rpc.MT5ManagerStub, login: int) -> List[int]:
    try:
        request = query_pb2.GetPositionsRequest(login=login)
        response = grpc_stub.GetPositions(request, timeout=10)
        
        if response.ret_code == 0 and hasattr(response, 'result'):
            return [pos.position for pos in response.result.data if pos.position > 0]
    except Exception as e:
        print(f"   ⚠️ 获取持仓列表失败: {e}")
    
    return []


def test_batch_close_positions(grpc_stub: rpc.MT5ManagerStub, login: int = 1000, position_ids: List[int] = None):
    print("\n" + "="*60)
    print("测试 BatchClosePositions - 批量平仓")
    print("="*60)
    
    if position_ids is None:
        print("\n📋 检查现有持仓...")
        existing_positions = get_open_positions(grpc_stub, login)
        
        if len(existing_positions) >= 3:
            position_ids = existing_positions[:5]
            print(f"   找到 {len(existing_positions)} 个持仓，使用前 {len(position_ids)} 个")
        else:
            print(f"\n📝 现有持仓不足 ({len(existing_positions)} 个)，创建测试持仓...")
            new_positions = create_test_positions(grpc_stub, login, count=3)
            position_ids = existing_positions + new_positions
            
            if len(position_ids) == 0:
                print("\n❌ 无法创建测试持仓，跳过测试")
                pytest.skip("No positions available")
    
    if len(position_ids) < 3:
        print(f"\n⚠️  警告: 持仓数量 ({len(position_ids)}) 少于3个")
    
    print(f"\n📋 待平仓的 ticket 列表: {position_ids}")
    
    try:
        request = async_trade_pb2.BatchClosePositionsRequest(
            login=login,
            positions=position_ids
        )
        
        print(f"\n📤 发送请求:")
        print(f"   登录ID: {login}")
        print(f"   持仓ID列表: {position_ids}")
        print(f"   持仓数量: {len(position_ids)}")
        
        start_time = time.time()
        response = grpc_stub.BatchClosePositions(request, timeout=30)
        elapsed = time.time() - start_time
        
        print(f"\n📥 响应结果:")
        print(f"   返回码: {response.ret_code}")
        print(f"   返回消息: {response.ret_msg}")
        print(f"   响应时间: {elapsed:.3f}s")
        
        if hasattr(response, 'summary'):
            print(f"\n🔢 执行汇总:")
            print(f"   总计: {response.summary.total}")
            print(f"   成功: {response.summary.success}")
            print(f"   失败: {response.summary.failed}")
            print(f"   成功率: {response.summary.success/response.summary.total*100:.1f}%")
        
        if hasattr(response, 'result') and response.result:
            print(f"\n📋 详细结果:")
            for i, result in enumerate(response.result.results, 1):
                status = "✅" if result.success else "❌"
                print(f"   {status} [{i}] 持仓ID: {result.position}")
                if result.error:
                    print(f"       错误: {result.error}")
                if result.profit:
                    print(f"       盈亏: {result.profit}")
        
        if response.ret_code == 0:
            print("\n✅ 批量平仓测试通过")
            assert True
        else:
            print(f"\n❌ 批量平仓测试失败: {response.ret_msg}")
            assert False, "测试失败"
            
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            pytest.skip(f"gRPC 服务不可达，跳过测试: {e.details()}")
        print(f"\n❌ gRPC错误: {e.code()} - {e.details()}")
        assert False, f"gRPC 错误: {e.code()} - {e.details()}"
    except Exception as e:
        print(f"\n❌ 异常: {e}")
        import traceback
        traceback.print_exc()
        assert False, "测试失败"


def test_copy_trade(grpc_stub: rpc.MT5ManagerStub, 
                   master_login: int = 1000, 
                   follower_logins: List[int] = None,
                   symbol: str = "EURUSD",
                   volume_multiplier: float = 1.0,
                   direction: str = "same"):
    print("\n" + "="*60)
    print("测试 CopyTrade - 跟单交易")
    print("="*60)
    
    if follower_logins is None:
        env_val = os.environ.get("MT5_FOLLOWER_LOGINS", "")
        if env_val:
            follower_logins = [int(x.strip()) for x in env_val.split(",") if x.strip()]
        else:
            pytest.skip("MT5_FOLLOWER_LOGINS 未设置，跳过 CopyTrade 测试 (设置示例: MT5_FOLLOWER_LOGINS=110002,110003,110004)")
    
    if len(follower_logins) < 3:
        print("\n⚠️  警告: 跟随账户数量少于3个，建议至少3个账户进行测试")
    
    try:
        request = async_trade_pb2.CopyTradeRequest(
            master_login=master_login,
            follower_logins=follower_logins,
            symbol=symbol,
            volume_multiplier=volume_multiplier,
            direction=direction
        )
        
        print(f"\n📤 发送请求:")
        print(f"   主账户: {master_login}")
        print(f"   跟随账户: {follower_logins} ({len(follower_logins)} 个)")
        print(f"   交易品种: {symbol}")
        print(f"   交易量倍数: {volume_multiplier}")
        print(f"   跟单方向: {direction}")
        
        start_time = time.time()
        response = grpc_stub.CopyTrade(request)
        elapsed = time.time() - start_time
        
        print(f"\n📥 响应结果:")
        print(f"   返回码: {response.ret_code}")
        print(f"   返回消息: {response.ret_msg}")
        print(f"   响应时间: {elapsed:.3f}s")
        
        if hasattr(response, 'result') and response.result:
            print(f"\n📋 详细结果:")
            for i, result in enumerate(response.result.results, 1):
                status = "✅" if result.success else "❌"
                print(f"   {status} [{i}] 跟随账户: {result.follower_login}")
                if result.order_id:
                    print(f"       订单ID: {result.order_id}")
                if result.error:
                    print(f"       错误: {result.error}")
        
        if response.ret_code == 0:
            print("\n✅ 跟单交易测试通过")
            assert True
        else:
            print(f"\n❌ 跟单交易测试失败: {response.ret_msg}")
            assert False, "测试失败"
            
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            pytest.skip(f"gRPC 服务不可达，跳过测试: {e.details()}")
        print(f"\n❌ gRPC错误: {e.code()} - {e.details()}")
        assert False, f"gRPC 错误: {e.code()} - {e.details()}"
    except Exception as e:
        print(f"\n❌ 异常: {e}")
        import traceback
        traceback.print_exc()
        assert False, "测试失败"


def test_concurrent_performance(grpc_stub: rpc.MT5ManagerStub, login: int = 1000, num_requests: int = 5):
    print("\n" + "="*60)
    print(f"测试并发性能 - {num_requests} 个并发请求")
    print("="*60)
    
    print(f"\n📝 创建 {num_requests * 2} 个测试持仓...")
    all_positions = create_test_positions(grpc_stub, login, count=num_requests * 2)
    
    if len(all_positions) < num_requests:
        print(f"\n⚠️ 持仓数量不足 ({len(all_positions)}), 跳过并发测试")
        pytest.skip(f"持仓数量不足 ({len(all_positions)})")
    
    positions_per_request = len(all_positions) // num_requests
    
    def make_batch_close_request(request_id: int) -> Dict[str, Any]:
        start_idx = request_id * positions_per_request
        end_idx = start_idx + positions_per_request
        request_positions = all_positions[start_idx:end_idx]
        
        try:
            start = time.time()
            request = async_trade_pb2.BatchClosePositionsRequest(
                login=login,
                positions=request_positions
            )
            response = grpc_stub.BatchClosePositions(request)
            elapsed = time.time() - start
            
            return {
                'request_id': request_id,
                'success': response.ret_code == 0,
                'elapsed': elapsed,
                'ret_code': response.ret_code,
                'ret_msg': response.ret_msg
            }
        except Exception as e:
            return {
                'request_id': request_id,
                'success': False,
                'elapsed': 0,
                'error': str(e)
            }
    
    print(f"\n🚀 启动 {num_requests} 个并发请求...")
    
    start_time = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(make_batch_close_request, i) for i in range(num_requests)]
        results = [future.result() for future in concurrent.futures.as_completed(futures)]
    
    total_elapsed = time.time() - start_time
    
    success_count = sum(1 for r in results if r['success'])
    failed_count = num_requests - success_count
    avg_elapsed = sum(r['elapsed'] for r in results) / len(results) if results else 0
    
    print(f"\n🔢 性能统计:")
    print(f"   总请求数: {num_requests}")
    print(f"   成功: {success_count} ({success_count/num_requests*100:.1f}%)")
    print(f"   失败: {failed_count} ({failed_count/num_requests*100:.1f}%)")
    print(f"   总耗时: {total_elapsed:.3f}s")
    print(f"   平均响应时间: {avg_elapsed:.3f}s")
    print(f"   吞吐量: {num_requests/total_elapsed:.2f} req/s")
    
    if failed_count > 0:
        print(f"\n❌ 失败的请求:")
        for r in results:
            if not r['success']:
                print(f"   请求#{r['request_id']}: {r.get('ret_msg', r.get('error', 'Unknown'))}")
    
    print(f"\n{'✅' if failed_count == 0 else '⚠️'} 并发性能测试完成")
    assert success_count > 0, f"并发测试失败: {failed_count}/{num_requests} 请求失败"


def test_partial_failure_scenario(grpc_stub: rpc.MT5ManagerStub, login: int = 1000):
    print("\n" + "="*60)
    print("测试部分失败场景")
    print("="*60)
    
    print("\n📝 创建测试持仓...")
    valid_positions = create_test_positions(grpc_stub, login, count=1)
    
    invalid_positions = [99999999, 88888888, 77777777]
    
    mixed_positions = valid_positions + invalid_positions
    
    if len(valid_positions) == 0:
        print("\n⚠️ 无法创建有效持仓，仅测试无效持仓")
        mixed_positions = invalid_positions
    
    try:
        request = async_trade_pb2.BatchClosePositionsRequest(
            login=login,
            positions=mixed_positions
        )
        
        print(f"\n📤 发送混合请求:")
        print(f"   有效持仓 ticket: {valid_positions}")
        print(f"   无效持仓 ticket: {invalid_positions}")
        print(f"   总计: {len(mixed_positions)} 个持仓")
        
        response = grpc_stub.BatchClosePositions(request)
        
        print(f"\n📥 响应结果:")
        print(f"   返回码: {response.ret_code}")
        print(f"   返回消息: {response.ret_msg}")
        
        if hasattr(response, 'result') and response.result:
            results = response.result.results
            success_count = sum(1 for r in results if r.success)
            failed_count = len(results) - success_count
            
            print(f"\n🔢 执行汇总:")
            print(f"   总计: {len(results)}")
            print(f"   成功: {success_count}")
            print(f"   失败: {failed_count}")
            
            expected_failed = len(invalid_positions)
            
            if failed_count >= expected_failed:
                print(f"\n✅ 部分失败场景测试通过")
                print(f"   预期至少 {expected_failed} 个失败，实际 {failed_count} 个")
                assert True
            else:
                print(f"\n⚠️  部分失败场景测试异常")
                print(f"   预期至少 {expected_failed} 个失败，但只有 {failed_count} 个")
                assert False, "测试失败"
        else:
            print("\n⚠️  响应中没有详细结果，根据返回码判断")
            assert response.ret_code != 0, "期望有错误返回码"
            
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            pytest.skip(f"gRPC 服务不可达，跳过测试: {e.details()}")
        print(f"\n❌ gRPC错误: {e.code()} - {e.details()}")
        assert False, f"gRPC 错误: {e.code()} - {e.details()}"
    except Exception as e:
        print(f"\n❌ 异常: {e}")
        import traceback
        traceback.print_exc()
        assert False, "测试失败"


def main():
    host = os.environ.get("MT5_HOST", "127.0.0.1")
    port = os.environ.get("MT5_PORT", "9001")
    
    print("\n" + "="*60)
    print(f"AsyncTradeService E2E 测试")
    print(f"连接: {host}:{port}")
    print("="*60)
    
    channel = grpc.insecure_channel(f"{host}:{port}")
    stub = rpc.MT5ManagerStub(channel)
    
    results = {}
    
    try:
        results['batch_close'] = test_batch_close_positions(stub)
        
        env_followers = os.environ.get("MT5_FOLLOWER_LOGINS", "")
        if env_followers:
            follower_logins = [int(x.strip()) for x in env_followers.split(",") if x.strip()]
            results['copy_trade'] = test_copy_trade(stub, follower_logins=follower_logins)
        else:
            print("\n⚠️  跳过 CopyTrade 测试: MT5_FOLLOWER_LOGINS 未设置")
            results['copy_trade'] = None
        
        results['concurrent'] = test_concurrent_performance(stub, num_requests=10)
        
        results['partial_failure'] = test_partial_failure_scenario(stub)
        
        print("\n" + "="*60)
        print("测试总结")
        print("="*60)
        
        total = len(results)
        passed = sum(1 for v in results.values() if v)
        
        for test_name, passed_flag in results.items():
            status = "✅ PASS" if passed_flag else "❌ FAIL"
            print(f"   {status} - {test_name}")
        
        print(f"\n总计: {passed}/{total} 测试通过 ({passed/total*100:.1f}%)")
        
        if passed == total:
            print("\n🎉 所有 AsyncTradeService 测试通过！")
        else:
            print(f"\n⚠️  {total - passed} 个测试失败，需要检查")
        
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
    finally:
        channel.close()


if __name__ == "__main__":
    main()
