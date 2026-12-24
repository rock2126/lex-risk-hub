#!/usr/bin/env python3

import concurrent.futures
import os
import sys
import time
from typing import Any, Dict, List

import grpc
import pytest

_server_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "server")
_pb2_dir = os.path.join(_server_dir, "pb2")
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)
if _pb2_dir not in sys.path:
    sys.path.insert(0, _pb2_dir)

from pb2 import batch_trade_pb2
from pb2 import mt5_service_pb2_grpc as rpc
from pb2 import query_pb2, trade_pb2


def create_test_positions(
    grpc_stub: rpc.MT5ManagerStub, login: int, count: int = 3, symbol: str = "EURUSD"
) -> List[int]:
    position_tickets = []

    for i in range(count):
        order_type = "BUY" if i % 2 == 0 else "SELL"

        request = trade_pb2.SendOrderRequest(
            login=login,
            symbol=symbol,
            volume_lots=0.01,
            order_type=order_type,
            price_order=0.0,
            price_sl=0.0,
            price_tp=0.0,
            comment=f"BatchClose test {i+1}",
        )

        try:
            response = grpc_stub.SendOrder(request, timeout=30)
            if response.ret_code == 0 and hasattr(response, "result"):
                ticket = response.result.order_ticket
                if ticket:
                    position_tickets.append(ticket)
                    print(f"   ✅ 创建持仓 #{i+1}: ticket={ticket}, order_type={order_type}")
                else:
                    print(f"   ⚠️ 订单 #{i+1} 已成交但未返回 ticket")
            else:
                print(f"   ❌ 创建持仓 #{i+1} 失败: {response.ret_msg}")
        except Exception as e:
            print(f"   ❌ 创建持仓 #{i+1} 异常: {e}")

        time.sleep(0.5)

    if position_tickets:
        print("   ⏳ 等待 MT5 处理完成...")
        time.sleep(1)

    return position_tickets


def get_open_positions(grpc_stub: rpc.MT5ManagerStub, login: int) -> List[int]:
    try:
        request = query_pb2.GetPositionsRequest(login=login)
        response = grpc_stub.GetPositions(request, timeout=10)

        if response.ret_code == 0 and hasattr(response, "result"):
            return [pos.position for pos in response.result.data if pos.position > 0]
    except Exception as e:
        print(f"   ⚠️ 获取持仓列表失败: {e}")

    return []


def test_batch_close_positions(
    grpc_stub: rpc.MT5ManagerStub, login: int = 1000, position_tickets: List[int] = None
):
    print("\n" + "=" * 60)
    print("测试 BatchClosePositions - 批量平仓")
    print("=" * 60)

    if position_tickets is None:
        print("\n📋 检查现有持仓...")
        existing_positions = get_open_positions(grpc_stub, login)

        if len(existing_positions) >= 3:
            position_tickets = existing_positions[:5]
            print(f"   找到 {len(existing_positions)} 个持仓，使用前 {len(position_tickets)} 个")
        else:
            print(f"\n📝 现有持仓不足 ({len(existing_positions)} 个)，创建测试持仓...")
            new_positions = create_test_positions(grpc_stub, login, count=3)
            position_tickets = existing_positions + new_positions

            if len(position_tickets) == 0:
                print("\n❌ 无法创建测试持仓，跳过测试")
                pytest.skip("No positions available")

    print(f"\n📋 待平仓的 ticket 列表: {position_tickets}")

    try:
        request = batch_trade_pb2.BatchClosePositionsRequest(
            login=login,
            position_tickets=position_tickets,
        )

        start_time = time.time()
        response = grpc_stub.BatchClosePositions(request, timeout=30)
        elapsed = time.time() - start_time

        print(f"\n📥 响应结果: ret_code={response.ret_code} ret_msg={response.ret_msg} elapsed={elapsed:.3f}s")

        if hasattr(response, "result") and response.result:
            for i, result in enumerate(response.result.results, 1):
                status = "✅" if result.success else "❌"
                print(
                    f"   {status} [{i}] position_ticket={result.position_ticket} "
                    f"deal_ticket={result.deal_ticket} profit={result.profit} error={result.error}"
                )

        assert response.ret_code == 0, f"批量平仓失败: {response.ret_msg}"

    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            pytest.skip(f"gRPC 服务不可达，跳过测试: {e.details()}")
        assert False, f"gRPC 错误: {e.code()} - {e.details()}"


def test_copy_trade(
    grpc_stub: rpc.MT5ManagerStub,
    master_login: int = 1000,
    follower_logins: List[int] = None,
    symbol: str = "EURUSD",
    volume_multiplier: float = 1.0,
    direction: str = "same",
):
    print("\n" + "=" * 60)
    print("测试 CopyTrade - 跟单交易")
    print("=" * 60)

    if follower_logins is None:
        env_val = os.environ.get("MT5_FOLLOWER_LOGINS", "")
        if env_val:
            follower_logins = [int(x.strip()) for x in env_val.split(",") if x.strip()]
        else:
            pytest.skip("MT5_FOLLOWER_LOGINS 未设置，跳过 CopyTrade 测试")

    try:
        request = batch_trade_pb2.CopyTradeRequest(
            master_login=master_login,
            follower_logins=follower_logins,
            symbol=symbol,
            volume_multiplier=volume_multiplier,
            direction=direction,
        )

        response = grpc_stub.CopyTrade(request)

        if hasattr(response, "result") and response.result:
            for i, result in enumerate(response.result.results, 1):
                status = "✅" if result.success else "❌"
                print(
                    f"   {status} [{i}] follower={result.follower_login} "
                    f"order_ticket={result.order_ticket} error={result.error}"
                )

        assert response.ret_code == 0, f"跟单交易失败: {response.ret_msg}"

    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            pytest.skip(f"gRPC 服务不可达，跳过测试: {e.details()}")
        assert False, f"gRPC 错误: {e.code()} - {e.details()}"


def test_concurrent_performance(grpc_stub: rpc.MT5ManagerStub, login: int = 1000, num_requests: int = 5):
    all_positions = create_test_positions(grpc_stub, login, count=num_requests * 2)

    if len(all_positions) < num_requests:
        pytest.skip(f"持仓数量不足 ({len(all_positions)})")

    positions_per_request = len(all_positions) // num_requests

    def make_batch_close_request(request_id: int) -> Dict[str, Any]:
        start_idx = request_id * positions_per_request
        end_idx = start_idx + positions_per_request
        request_positions = all_positions[start_idx:end_idx]

        try:
            start = time.time()
            request = batch_trade_pb2.BatchClosePositionsRequest(
                login=login,
                position_tickets=request_positions,
            )
            response = grpc_stub.BatchClosePositions(request)
            elapsed = time.time() - start

            return {
                "request_id": request_id,
                "success": response.ret_code == 0,
                "elapsed": elapsed,
                "ret_code": response.ret_code,
                "ret_msg": response.ret_msg,
            }
        except Exception as e:
            return {"request_id": request_id, "success": False, "elapsed": 0, "error": str(e)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(make_batch_close_request, i) for i in range(num_requests)]
        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    success_count = sum(1 for r in results if r["success"])
    assert success_count > 0, f"并发测试失败: {num_requests - success_count}/{num_requests} 请求失败"


def test_partial_failure_scenario(grpc_stub: rpc.MT5ManagerStub, login: int = 1000):
    valid_positions = create_test_positions(grpc_stub, login, count=1)
    invalid_positions = [99999999, 88888888, 77777777]
    mixed_positions = valid_positions + invalid_positions if valid_positions else invalid_positions

    try:
        request = batch_trade_pb2.BatchClosePositionsRequest(
            login=login,
            position_tickets=mixed_positions,
        )
        response = grpc_stub.BatchClosePositions(request)

        if hasattr(response, "result") and response.result:
            results = response.result.results
            failed_count = sum(1 for r in results if not r.success)
            assert failed_count >= len(invalid_positions)
        else:
            assert response.ret_code != 0

    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.UNAVAILABLE:
            pytest.skip(f"gRPC 服务不可达，跳过测试: {e.details()}")
        assert False, f"gRPC 错误: {e.code()} - {e.details()}"


def main():
    host = os.environ.get("MT5_HOST", "127.0.0.1")
    port = os.environ.get("MT5_PORT", "9001")

    print("\n" + "=" * 60)
    print(f"BatchTradeService E2E 测试 ({host}:{port})")
    print("=" * 60)

    channel = grpc.insecure_channel(f"{host}:{port}")
    stub = rpc.MT5ManagerStub(channel)
    try:
        test_batch_close_positions(stub)
        env_followers = os.environ.get("MT5_FOLLOWER_LOGINS", "")
        if env_followers:
            follower_logins = [int(x.strip()) for x in env_followers.split(",") if x.strip()]
            test_copy_trade(stub, follower_logins=follower_logins)
        test_concurrent_performance(stub, num_requests=10)
        test_partial_failure_scenario(stub)
    finally:
        channel.close()


if __name__ == "__main__":
    main()
