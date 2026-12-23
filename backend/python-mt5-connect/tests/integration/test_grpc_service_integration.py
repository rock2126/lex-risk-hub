# -*- coding: utf-8 -*-
import pytest
import os

if not os.environ.get('RUN_GRPC_TESTS'):
    pytest.skip("Skipping gRPC tests (set RUN_GRPC_TESTS=1 to enable)", allow_module_level=True)

import grpc

pytestmark = [
    pytest.mark.integration,
    pytest.mark.requires_mt5,
    pytest.mark.timeout(30)
]


class TestGrpcServiceIntegration:
    
    @pytest.fixture
    def grpc_channel(self):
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
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../server'))
        
        from pb2 import mt5_service_pb2_grpc
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_get_user(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetUserRequest(login=1000)
        response = mt5_stub.GetUser(request, timeout=10)
        
        assert response.ret_code == 0, f"GetUser failed: {response.ret_msg}"
        assert response.result.login == 1000
        assert response.result.name != ""
    
    def test_get_account(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetAccountRequest(login=1000)
        response = mt5_stub.GetAccount(request, timeout=10)
        
        assert response.ret_code == 0, f"GetAccount failed: {response.ret_msg}"
        assert response.result.login == 1000
        assert isinstance(response.result.balance, (int, float))
    
    def test_get_positions(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetPositionsRequest(login=1000)
        response = mt5_stub.GetPositions(request, timeout=10)
        
        assert response.ret_code == 0, f"GetPositions failed: {response.ret_msg}"
    
    def test_get_deals(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetDealsRequest(**{
            "login": 1000,
            "from": 0,
            "to": 9999999999,
        })
        response = mt5_stub.GetDeals(request, timeout=10)
        
        assert response.ret_code == 0, f"GetDeals failed: {response.ret_msg}"
    
    def test_get_all_symbols(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetAllSymbolsRequest()
        response = mt5_stub.GetAllSymbols(request, timeout=30)
        
        assert response.ret_code == 0, f"GetAllSymbols failed: {response.ret_msg}"
        assert len(response.result.data) > 0, "No symbols returned"
        
        symbols = [s.symbol for s in response.result.data]
        assert len(symbols) > 0
    
    def test_get_symbol(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetSymbolRequest(name="EURUSD")
        response = mt5_stub.GetSymbol(request, timeout=10)
        
        assert response.ret_code == 0, f"GetSymbol failed: {response.ret_msg}"
        assert response.result.symbol == "EURUSD"


class TestGrpcQuotesIntegration:
    
    @pytest.fixture
    def grpc_channel(self):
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
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../server'))
        
        from pb2 import mt5_service_pb2_grpc
        return mt5_service_pb2_grpc.MT5ManagerStub(grpc_channel)
    
    def test_get_ticks(self, mt5_stub):
        import pb2 as pb
        
        request = pb.GetTicksRequest(symbol="EURUSD")
        response = mt5_stub.GetTicks(request, timeout=10)
        
        assert response.ret_code == 0, f"GetTicks failed: {response.ret_msg}"
    
    def test_get_klines(self, mt5_stub):
        import pb2 as pb
        import time
        
        now = int(time.time())
        request = pb.GetKlinesRequest(
            symbol="EURUSD",
            interval="1m",
            from_timestamp=now - 3600,
            to_timestamp=now,
            limit=100
        )
        response = mt5_stub.GetKlines(request, timeout=10)
        
        assert response.ret_code == 0, f"GetKlines failed: {response.ret_msg}"
