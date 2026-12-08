# -*- coding: utf-8 -*-
"""gRPC 服务集成测试

测试 gRPC 服务与远程 MT5 服务器的真实交互:
- 连接和认证
- 用户查询
- 账户查询
- 订单操作

注意：这些测试需要设置 RUN_GRPC_TESTS=1 环境变量才会运行
"""
import pytest
import os

# 如果没有设置 RUN_GRPC_TESTS，跳过所有测试
if not os.environ.get('RUN_GRPC_TESTS'):
    pytest.skip("Skipping gRPC tests (set RUN_GRPC_TESTS=1 to enable)", allow_module_level=True)

import grpc

# 标记为集成测试，需要远程 MT5 服务器
pytestmark = [
    pytest.mark.integration,
    pytest.mark.requires_mt5,
    pytest.mark.timeout(30)  # 每个测试最多 30 秒
]


class TestGrpcServiceIntegration:
    """gRPC 服务集成测试 - 需要远程 MT5 Manager 服务"""
    
    @pytest.fixture
    def grpc_channel(self):
        """创建 gRPC channel 连接到远程服务"""
        host = os.environ.get('MT5_HOST', '127.0.0.1')
        port = os.environ.get('MT5_PORT', '9001')
        
        target = f"{host}:{port}"
        
        try:
            channel = grpc.insecure_channel(target)
            # 检查连接
            grpc.channel_ready_future(channel).result(timeout=5)
        except grpc.FutureTimeoutError:
            pytest.skip(f"Cannot connect to gRPC server at {target}")
        
        yield channel
        channel.close()
    
    @pytest.fixture
    def mt5_stub(self, grpc_channel):
        """创建 MT5Manager stub"""
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../server'))
        
        from pb2 import mt5_service_pb2_grpc
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_get_user(self, mt5_stub):
        """测试获取用户信息"""
        import pb2 as pb
        
        request = pb.GetUserRequest(login=1000)
        response = mt5_stub.GetUser(request, timeout=10)
        
        assert response.ret_code == 0, f"GetUser failed: {response.ret_msg}"
        assert response.result.login == 1000
        assert response.result.name != ""
    
    def test_get_account(self, mt5_stub):
        """测试获取账户信息"""
        import pb2 as pb
        
        request = pb.GetAccountRequest(login=1000)
        response = mt5_stub.GetAccount(request, timeout=10)
        
        assert response.ret_code == 0, f"GetAccount failed: {response.ret_msg}"
        assert response.result.login == 1000
        # 余额应该是数字
        assert isinstance(response.result.balance, (int, float))
    
    def test_get_positions(self, mt5_stub):
        """测试获取持仓列表"""
        import pb2 as pb
        
        request = pb.GetPositionsRequest(login=1000)
        response = mt5_stub.GetPositions(request, timeout=10)
        
        assert response.ret_code == 0, f"GetPositions failed: {response.ret_msg}"
        # 结果可以为空，但不应该报错
    
    def test_get_deals(self, mt5_stub):
        """测试获取成交历史"""
        import pb2 as pb
        
        # proto 字段为 from/to，from 是 Python 关键字，需用 dict 展开构造
        request = pb.GetDealsRequest(**{
            "login": 1000,
            "from": 0,
            "to": 9999999999,
        })
        response = mt5_stub.GetDeals(request, timeout=10)
        
        assert response.ret_code == 0, f"GetDeals failed: {response.ret_msg}"
    
    def test_get_all_symbols(self, mt5_stub):
        """测试获取所有交易品种 (使用 QueryService)"""
        import pb2 as pb
        
        request = pb.GetAllSymbolsRequest()
        response = mt5_stub.GetAllSymbols(request, timeout=30)
        
        assert response.ret_code == 0, f"GetAllSymbols failed: {response.ret_msg}"
        assert len(response.result.data) > 0, "No symbols returned"
        
        # 检查常见品种
        symbols = [s.symbol for s in response.result.data]
        # 至少应该有一些品种
        assert len(symbols) > 0
    
    def test_get_symbol(self, mt5_stub):
        """测试获取单个交易品种 (使用 QueryService)"""
        import pb2 as pb
        
        request = pb.GetSymbolRequest(name="EURUSD")
        response = mt5_stub.GetSymbol(request, timeout=10)
        
        assert response.ret_code == 0, f"GetSymbol failed: {response.ret_msg}"
        assert response.result.symbol == "EURUSD"


class TestGrpcQuotesIntegration:
    """行情服务集成测试"""
    
    @pytest.fixture
    def grpc_channel(self):
        """创建 gRPC channel"""
        host = os.environ.get('MT5_HOST', '127.0.0.1')
        port = os.environ.get('MT5_PORT', '9001')
        
        target = f"{host}:{port}"
        
        try:
            channel = grpc.insecure_channel(target)
            grpc.channel_ready_future(channel).result(timeout=5)
        except grpc.FutureTimeoutError:
            pytest.skip(f"Cannot connect to gRPC server at {target}")
        
        yield channel
        channel.close()
    
    @pytest.fixture
    def mt5_stub(self, grpc_channel):
        """创建 MT5Manager stub"""
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../server'))
        
        from pb2 import mt5_service_pb2_grpc
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_get_ticks(self, mt5_stub):
        """测试获取 Tick 数据"""
        import pb2 as pb
        
        request = pb.GetTicksRequest(symbol="EURUSD")
        response = mt5_stub.GetTicks(request, timeout=10)
        
        # GetTicks 可能返回空（如果 Pumping 没有收到数据）
        # 但不应该报错
        assert response.ret_code == 0, f"GetTicks failed: {response.ret_msg}"
    
    def test_get_klines(self, mt5_stub):
        """测试获取 K 线数据"""
        import pb2 as pb
        import time
        
        now = int(time.time())
        request = pb.GetKlinesRequest(
            symbol="EURUSD",
            interval="1m",
            from_timestamp=now - 3600,  # 1小时前
            to_timestamp=now,
            limit=100
        )
        response = mt5_stub.GetKlines(request, timeout=10)
        
        # K 线可能为空（如果没有聚合数据）
        assert response.ret_code == 0, f"GetKlines failed: {response.ret_msg}"
