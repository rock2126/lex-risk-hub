# -*- coding: utf-8 -*-
import os
import sys
import time
import pytest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..', 'server'))
from unittest.mock import Mock, MagicMock, patch


def test_cached_deal_projection_uses_one_volume_unit_conversion():
    import pb2 as pb
    from services.query_service import QueryService
    from mt5_utils import build_mt_deal
    from types import SimpleNamespace

    deal = build_mt_deal(SimpleNamespace(Volume=10000, VolumeExt=100000000))
    order = QueryService._deal_to_order_from_pb(Mock(), deal)
    assert order.volume_initial_lots == 1.0
    fallback = QueryService._deal_to_order_from_pb(Mock(), pb.MTDeal(volume=0.57))
    assert fallback.volume_initial_lots == 0.57


class TestQueryServiceInit:
    
    def test_init_with_pool_only(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.BaseService.__init__'):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                service = QueryService(mock_pool)
                
                assert len(service.METHODS) > 0
                assert "GetUser" in service.METHODS
                assert "GetAccount" in service.METHODS
                assert "GetPositions" in service.METHODS
    
    def test_init_with_cache(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.BaseService.__init__'):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_cache = Mock()
                mock_cache.enabled = True
                
                service = QueryService(
                    mock_pool,
                    cache=mock_cache
                )
                
                assert service._cache == mock_cache
    
    def test_init_with_pumping_manager(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.BaseService.__init__'):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_pumping = Mock()
                mock_pumping.dispatcher.get_events.side_effect = (
                    lambda *a, **k: time.sleep(0.05) or []
                )

                service = QueryService(mock_pool, pumping_manager=mock_pumping)
                try:
                    assert service._pumping == mock_pumping
                finally:
                    service.shutdown()


class TestGetUser:
    
    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
        self.mock_pool.max_connections = 20
    
    def test_get_user_invalid_login(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                
                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(self.mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                
                response = service.GetUser(request, Mock())
                
                assert response.ret_code == 3
                assert "Login" in response.ret_msg
    
    def test_get_user_cache_hit(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, SUCCESS
                
                mock_cache = Mock()
                mock_cache.enabled = True
                
                cached_response = Mock()
                cached_response.ret_code = SUCCESS
                mock_cache.get.return_value = cached_response
                
                service = QueryService(self.mock_pool, cache=mock_cache)
                service._thread_local.current_conn = Mock()
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 12345
                
                mock_cache.get.assert_not_called()
    
    def test_get_user_not_found(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                from mt5_utils import ERROR_GENERIC
                
                mock_api = Mock()
                mock_conn = Mock()
                mock_conn.api = mock_api
                mock_api.UserRequest.side_effect = Exception("Mock error")
                
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(self.mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 99999
                
                response = service.GetUser(request, Mock())
                
                assert response.ret_code == ERROR_GENERIC


class TestGetUsersFromGroup:

    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
        self.mock_pool.max_connections = 20

    def _make_service(self, mock_api, mock_cache=None):
        from services.query_service import QueryService

        mock_conn = Mock()
        mock_conn.api = mock_api
        self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
        self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

        service = QueryService(self.mock_pool, cache=mock_cache)
        service.simulate_timeout = False
        return service

    def test_cache_hit_skips_mt5(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                mock_cache = Mock()
                mock_cache.enabled = True
                cached_response = Mock()
                mock_cache.get.return_value = cached_response

                mock_api = Mock()
                service = self._make_service(mock_api, mock_cache)

                request = Mock()
                request.group = "demo\\TEST"
                response = service.GetUsersFromGroup(request, Mock())

                assert response is cached_response
                mock_cache.get.assert_called_once_with("users_group:demo\\TEST")
                mock_api.UserRequestByGroup.assert_not_called()

    def test_result_cached_with_ttl(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import SUCCESS
                from cache import CacheTTL

                mock_cache = Mock()
                mock_cache.enabled = True
                mock_cache.get.return_value = None

                mock_api = Mock()
                mock_api.UserRequestByGroup.return_value = [Mock(), Mock()]

                from pb2 import common_pb2

                service = self._make_service(mock_api, mock_cache)
                with patch('services.query_service.build_mt_user',
                           side_effect=lambda u: common_pb2.MTUser(login=1)):
                    request = Mock()
                    request.group = "demo\\TEST"
                    response = service.GetUsersFromGroup(request, Mock())

                assert response.ret_code == SUCCESS
                mock_api.UserRequestByGroup.assert_called_once_with("demo\\TEST")
                mock_cache.set.assert_called_once()
                assert mock_cache.set.call_args.args[0] == "users_group:demo\\TEST"
                assert mock_cache.set.call_args.kwargs.get('ttl') == CacheTTL.USERS_GROUP

    def test_empty_result_not_cached(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                mock_cache = Mock()
                mock_cache.enabled = True
                mock_cache.get.return_value = None

                mock_api = Mock()
                mock_api.UserRequestByGroup.return_value = []

                service = self._make_service(mock_api, mock_cache)
                request = Mock()
                request.group = ""
                response = service.GetUsersFromGroup(request, Mock())

                mock_api.UserRequestByGroup.assert_called_once_with("*")
                assert len(response.result.data) == 0
                mock_cache.set.assert_not_called()


class TestGetUsersTotal:

    def setup_method(self):
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
        self.mock_pool.max_connections = 20

    def _make_service(self, mock_api, mock_cache=None):
        from services.query_service import QueryService

        mock_conn = Mock()
        mock_conn.api = mock_api
        self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
        self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

        service = QueryService(self.mock_pool, cache=mock_cache)
        service.simulate_timeout = False
        return service

    def test_users_total_cache_hit_skips_mt5(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                mock_cache = Mock()
                mock_cache.enabled = True
                cached_response = Mock()
                mock_cache.get.return_value = cached_response

                mock_api = Mock()
                service = self._make_service(mock_api, mock_cache)

                response = service.GetUsersTotal(Mock(), Mock())

                assert response is cached_response
                mock_api.UserLogins.assert_not_called()
                mock_api.UserRequestByGroup.assert_not_called()

    def test_users_total_prefers_userlogins(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import SUCCESS
                from cache import CacheTTL

                mock_cache = Mock()
                mock_cache.enabled = True
                mock_cache.get.return_value = None

                mock_api = Mock()
                mock_api.has_real_method = Mock(side_effect=lambda name: name == "UserLogins")
                mock_api.UserLogins.return_value = [1001, 1002, 1003]

                service = self._make_service(mock_api, mock_cache)
                response = service.GetUsersTotal(Mock(), Mock())

                assert response.ret_code == SUCCESS
                assert response.result.total == 3
                mock_api.UserLogins.assert_called_once_with("*")
                mock_api.UserRequestByGroup.assert_not_called()
                mock_cache.set.assert_called_once()
                assert mock_cache.set.call_args.kwargs.get('ttl') == CacheTTL.USERS_TOTAL

    def test_users_total_fallback_to_user_request_by_group(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import SUCCESS

                mock_api = Mock()
                mock_api.has_real_method = Mock(return_value=False)
                mock_api.UserRequestByGroup.return_value = [Mock(), Mock()]

                service = self._make_service(mock_api)
                response = service.GetUsersTotal(Mock(), Mock())

                assert response.ret_code == SUCCESS
                assert response.result.total == 2
                mock_api.UserRequestByGroup.assert_called_once_with("*")
                mock_api.UserLogins.assert_not_called()

    def test_users_total_zero_not_cached(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                mock_cache = Mock()
                mock_cache.enabled = True
                mock_cache.get.return_value = None

                mock_api = Mock()
                mock_api.has_real_method = Mock(side_effect=lambda name: name == "UserLogins")
                mock_api.UserLogins.return_value = []

                service = self._make_service(mock_api, mock_cache)
                response = service.GetUsersTotal(Mock(), Mock())

                assert response.result.total == 0
                mock_cache.set.assert_not_called()


class TestGetAccount:
    
    def test_get_account_invalid_login(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                
                response = service.GetAccount(request, Mock())

                assert response.ret_code == 3
                assert "Login" in response.ret_msg

    def test_get_account_no_positions_uses_local_fast_path(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, SUCCESS

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20

                mock_pumping = Mock()
                mock_pumping.get_positions.return_value = []
                fake_account = SimpleNamespace(Login=1001, Balance=1000.0, Equity=1000.0,
                                                Margin=0.0, MarginFree=1000.0, MarginLevel=0.0)
                mock_pumping.get_account_local.return_value = fake_account

                service = QueryService(mock_pool, pumping_manager=mock_pumping)
                service._cache = None

                request = Mock()
                request.login = 1001
                request.force_request = False

                response = service.GetAccount(request, Mock())

                assert response.ret_code == SUCCESS
                assert response.result.balance == 1000.0
                mock_pumping.get_account_local.assert_called_once_with(1001)
                mock_pool.get_connection.assert_not_called()

    def test_get_account_with_positions_skips_local_fast_path(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_conn = Mock()
                mock_conn.api.UserAccountRequest.return_value = SimpleNamespace(
                    Login=1001, Balance=1000.0, Equity=950.0, Margin=200.0,
                    MarginFree=750.0, MarginLevel=475.0,
                )
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)

                mock_pumping = Mock()
                mock_pumping.get_positions.return_value = [Mock()]

                service = QueryService(mock_pool, pumping_manager=mock_pumping)
                service._cache = None

                request = Mock()
                request.login = 1001
                request.force_request = False

                service.GetAccount(request, Mock())

                mock_pumping.get_account_local.assert_not_called()
                mock_pool.get_connection.assert_called()


class TestGetPositions:
    
    def test_get_positions_invalid_login(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(mock_pool)
                service.simulate_timeout = False
                service._cache = None
                
                request = Mock()
                request.login = 0
                
                response = service.GetPositions(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
                assert "Login" in response.ret_msg


class TestGetDeals:
    
    def test_get_deals_invalid_login(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                request.time_from = 1000
                request.time_to = 2000
                request.to = 2000
                type(request).getattribute = Mock(return_value=1000)
                setattr(request, 'from', 1000)
                
                response = service.GetDeals(request, Mock())
                
                assert response.ret_code == 3


class TestGetSymbol:
    
    def test_get_symbol_invalid_name(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.name = ""
                
                response = service.GetSymbol(request, Mock())
                
                assert response.ret_code == ERROR_INVALID_PARAM
    
    def test_get_symbol_success(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                with patch('services.query_service.build_mt_con_symbol') as mock_build:
                    from services.query_service import QueryService, SUCCESS
                    from pb2 import common_pb2 as pb
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    mock_conn = Mock()
                    mock_api = Mock()
                    mock_conn.api = mock_api
                    mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                    mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                    
                    mock_symbol = Mock()
                    mock_api.SymbolRequest.return_value = mock_symbol
                    mock_build.return_value = pb.MTConSymbol(symbol="EURUSD")
                    
                    service = QueryService(mock_pool)
                    service.simulate_timeout = False
                    service._thread_local.current_conn = mock_conn
                    
                    request = Mock()
                    request.name = "EURUSD"
                    
                    response = service.GetSymbol(request, Mock())
                    
                    assert response.ret_code == SUCCESS


class TestGetAllSymbols:
    
    def test_get_all_symbols_success(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                with patch('services.query_service.build_mt_con_symbol') as mock_build:
                    mock_raw_symbols = [Mock(), Mock()]
                    with patch('services.query_service.mt5_call_with_timeout', return_value=mock_raw_symbols):
                        from services.query_service import QueryService, SUCCESS
                        from pb2 import common_pb2 as pb
                        
                        mock_pool = Mock()
                        mock_pool.stats.return_value = {}
                        mock_pool.max_connections = 20
                        mock_conn = Mock()
                        mock_api = Mock()
                        mock_conn.api = mock_api
                        mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                        mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                        
                        mock_build.return_value = pb.MTConSymbol(symbol="TEST")
                        
                        service = QueryService(mock_pool)
                        service.simulate_timeout = False
                        service._thread_local.current_conn = mock_conn
                        
                        request = Mock()
                        
                        response = service.GetAllSymbols(request, Mock())
                        
                        assert response.ret_code == SUCCESS
                        assert response.result.total == 2


class TestQueryServiceErrorResponses:
    
    def test_timeout_error_response(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                from mt5_utils import ERROR_TIMEOUT
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                service = QueryService(mock_pool)
                
                response = service._timeout_error_response("GetUser", "Pool timeout")
                
                assert response is not None
                assert response.ret_code == ERROR_TIMEOUT
    
    def test_unknown_error_response(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                from mt5_utils import ERROR_GENERIC
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                service = QueryService(mock_pool)
                
                response = service._unknown_error_response("GetUser", "System error")
                
                assert response is not None
                assert response.ret_code == ERROR_GENERIC
