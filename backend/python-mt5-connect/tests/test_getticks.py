#!/usr/bin/env python3
"""测试 GetTicks API

测试从 MT5 获取历史 Tick 数据
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))

import grpc
from pb2.mt5_service_pb2_grpc import MT5ManagerStub
import pb2 as pb
from datetime import datetime, timedelta


def test_get_ticks(stub, symbol, hours=1):
    """测试 GetTicks"""
    print(f"\n{'='*60}")
    print(f"测试 GetTicks - {symbol}")
    print('='*60)
    
    try:
        # 获取过去N小时的 tick 数据
        now = int(datetime.now().timestamp())
        from_time = now - (hours * 3600)
        
        request = pb.GetTicksRequest(
            symbol=symbol,
            from_timestamp=from_time,
            to_timestamp=now,
            limit=100,  # 限制返回100条
        )
        
        print(f"\n  请求参数:")
        print(f"    symbol: {symbol}")
        print(f"    from_timestamp: {from_time} ({datetime.fromtimestamp(from_time)})")
        print(f"    to_timestamp: {now} ({datetime.fromtimestamp(now)})")
        print(f"    时间范围: 过去{hours}小时")
        print(f"    limit: 100")
        
        response = stub.GetTicks(request)
        
        print(f"\n  响应:")
        print(f"    ret_code: {response.ret_code}")
        print(f"    ret_msg: {response.ret_msg}")
        
        ticks = response.result.data if response.result else []
        print(f"    ticks数量: {len(ticks)}")
        
        if ticks:
            print(f"\n  前5条 Tick 数据:")
            for i, tick in enumerate(ticks[:5]):
                tick_time = datetime.fromtimestamp(tick.time)
                print(f"    [{i+1}] time={tick_time}, bid={tick.bid}, ask={tick.ask}, volume={tick.volume}")
        else:
            print(f"\n  ⚠️  没有返回 tick 数据")
            
    except grpc.RpcError as e:
        print(f"\n  ❌ gRPC错误: {e.code()} - {e.details()}")
    except Exception as e:
        print(f"\n  ❌ 错误: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='测试 GetTicks API')
    parser.add_argument('--host', default='127.0.0.1', 
                        help='gRPC服务地址')
    parser.add_argument('--port', type=int, default=9001, help='gRPC服务端口')
    parser.add_argument('--symbol', default='EURUSD', help='交易品种符号')
    parser.add_argument('--hours', type=int, default=168, help='时间范围（小时），默认168小时=7天')
    
    args = parser.parse_args()
    
    print(f"连接到 MT5 Manager gRPC 服务: {args.host}:{args.port}")
    print("="*60)
    
    channel = grpc.insecure_channel(f"{args.host}:{args.port}")
    stub = MT5ManagerStub(channel)
    
    try:
        # 测试多个常见符号
        test_symbols = [args.symbol] if args.symbol != 'EURUSD' else ['EURUSD', 'GBPUSD', 'USDJPY', 'XAUUSD', 'BTCUSD']
        
        for symbol in test_symbols:
            test_get_ticks(stub, symbol, args.hours)
        print("\n✅ 测试完成")
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
    finally:
        channel.close()
