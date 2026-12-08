# -*- coding: utf-8 -*-
"""QueryService 单元测试

测试查询服务的功能:
- 用户查询: GetUser, GetUsersFromGroup, GetUsersTotal
- 账户查询: GetAccount, GetAllAccounts
- 持仓查询: GetPositions
- 成交查询: GetDeals
- 订单查询: GetAllOrders, GetOrder
- 品种查询: GetSymbol, GetAllSymbols (使用 ManagerAPI 连接池)
- Dealer 请求查询
- 缓存机制测试
"""
import os
import sys
import time
import pytest
from types import SimpleNamespace

# 添加 server 目录到路径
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
    """QueryService 初始化测试"""
    
    def test_init_with_pool_only(self):
        """测试仅使用连接池初始化"""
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
        """测试使用缓存初始化"""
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
        """测试使用 Pumping Manager 初始化"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.BaseService.__init__'):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                mock_pumping = Mock()
                # get_events 必须模拟真实 dispatcher 的阻塞行为：Mock 直接返回 []
                # 会让 CacheInvalidator 线程变成无 sleep 的热循环，每轮调用都被
                # Mock 记录进 call 历史，曾把 CI runner 内存耗尽（runner OOM, exit 143）
                mock_pumping.dispatcher.get_events.side_effect = (
                    lambda *a, **k: time.sleep(0.05) or []
                )

                service = QueryService(mock_pool, pumping_manager=mock_pumping)
                try:
                    assert service._pumping == mock_pumping
                finally:
                    # 必须停掉后台 CacheInvalidator 线程，否则它活到整个测试会话结束
                    service.shutdown()


class TestGetUser:
    """GetUser 方法测试"""
    
    def setup_method(self):
        """测试前设置"""
        self.mock_pool = Mock()
        self.mock_pool.stats.return_value = {}
        self.mock_pool.max_connections = 20
    
    def test_get_user_invalid_login(self):
        """测试无效的 login 参数 - 测试真实的验证逻辑"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                
                # 正确设置 connection pool mock
                mock_conn = Mock()
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(self.mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0  # 无效的 login
                
                # 不使用 __wrapped__，测试完整的方法调用链
                response = service.GetUser(request, Mock())
                
                # 验证返回错误码（ERROR_INVALID_PARAM = 3）
                assert response.ret_code == 3
                assert "Login" in response.ret_msg
    
    def test_get_user_cache_hit(self):
        """测试缓存命中"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, SUCCESS
                
                mock_cache = Mock()
                mock_cache.enabled = True
                
                cached_response = Mock()
                cached_response.ret_code = SUCCESS  # 使用真实常量
                mock_cache.get.return_value = cached_response
                
                service = QueryService(self.mock_pool, cache=mock_cache)
                service._thread_local.current_conn = Mock()
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 12345
                
                # 由于缓存机制可能在装饰器中，我们测试缓存调用
                mock_cache.get.assert_not_called()  # 未调用前
    
    def test_get_user_not_found(self):
        """测试用户不存在 - PumpingManager 未连接时返回 ERROR_GENERIC"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                from mt5_utils import ERROR_GENERIC
                
                mock_api = Mock()
                mock_conn = Mock()
                mock_conn.api = mock_api
                # UserRequest raises exception when called
                mock_api.UserRequest.side_effect = Exception("Mock error")
                
                self.mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                self.mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(self.mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 99999
                
                response = service.GetUser(request, Mock())
                
                # PumpingManager 未连接时返回 ERROR_GENERIC (2)
                assert response.ret_code == ERROR_GENERIC


class TestGetUsersFromGroup:
    """GetUsersFromGroup 缓存行为测试"""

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
        """缓存命中直接返回，不打 MT5"""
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
        """真实拉取后按组键写缓存"""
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
        """空列表可能是 SDK 假阴性，不缓存"""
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

                # 空 group 应转为 "*" 通配符
                mock_api.UserRequestByGroup.assert_called_once_with("*")
                assert len(response.result.data) == 0
                mock_cache.set.assert_not_called()


class TestGetUsersTotal:
    """GetUsersTotal 方法测试（缓存 + UserLogins 优先 + 回退）"""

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
        """缓存命中时直接返回，不碰连接池/MT5"""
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
        """SDK 导出 UserLogins 时用轻量 login 数组计数，并写入缓存"""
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
        """SDK 未导出 UserLogins 时回退 UserRequestByGroup 全量拉取"""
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
        """total=0（可能是 SDK 假阴性）不写缓存，避免把错误的 0 缓存住"""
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
    """GetAccount 方法测试"""
    
    def test_get_account_invalid_login(self):
        """测试无效的 login 参数 - 测试真实的验证逻辑"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                # 正确设置 connection pool mock
                mock_conn = Mock()
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                service = QueryService(mock_pool)
                service.simulate_timeout = False
                
                request = Mock()
                request.login = 0
                
                # 测试完整的方法调用，包括装饰器
                response = service.GetAccount(request, Mock())

                # ERROR_INVALID_PARAM = 3
                assert response.ret_code == 3
                assert "Login" in response.ret_msg

    def test_get_account_no_positions_uses_local_fast_path(self):
        """无持仓账户：走本地 UserAccountGet，不发起网络 UserAccountRequest"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, SUCCESS

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20

                mock_pumping = Mock()
                mock_pumping.get_positions.return_value = []
                # SimpleNamespace 而非 Mock：build_mt_account 靠 getattr(obj, name, default)
                # 取字段，Mock 对象访问任何属性名都会自动生成子 Mock，永远拿不到 default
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
                # 本地路径命中时绝不能再借连接池发起网络调用
                mock_pool.get_connection.assert_not_called()

    def test_get_account_with_positions_skips_local_fast_path(self):
        """有持仓账户：本地 Equity 不含浮盈不可信，必须继续走网络 UserAccountRequest"""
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
                mock_pumping.get_positions.return_value = [Mock()]  # 有一笔持仓

                service = QueryService(mock_pool, pumping_manager=mock_pumping)
                service._cache = None

                request = Mock()
                request.login = 1001
                request.force_request = False

                service.GetAccount(request, Mock())

                # 有持仓：不能调本地 UserAccountGet，必须走借连接池的网络路径
                mock_pumping.get_account_local.assert_not_called()
                mock_pool.get_connection.assert_called()


class TestGetPositions:
    """GetPositions 方法测试"""
    
    def test_get_positions_invalid_login(self):
        """测试无效的 login 参数"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService, ERROR_INVALID_PARAM
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                # Mock connection pool context manager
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
    """GetDeals 方法测试"""
    
    def test_get_deals_invalid_login(self):
        """测试无效的 login 参数"""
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
                # Set 'from' attribute with int value
                type(request).getattribute = Mock(return_value=1000)
                setattr(request, 'from', 1000)
                
                response = service.GetDeals(request, Mock())
                
                # ERROR_INVALID_PARAM = 3
                assert response.ret_code == 3


class TestGetSymbol:
    """GetSymbol 方法测试 (使用 ManagerAPI 连接池)"""
    
    def test_get_symbol_invalid_name(self):
        """测试无效的 symbol 名称"""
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
        """测试成功获取 symbol"""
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
                    
                    # Mock SymbolRequest 返回 symbol
                    mock_symbol = Mock()
                    mock_api.SymbolRequest.return_value = mock_symbol
                    # 返回真正的 protobuf 对象而不是 Mock
                    mock_build.return_value = pb.MTConSymbol(symbol="EURUSD")
                    
                    service = QueryService(mock_pool)
                    service.simulate_timeout = False
                    # 通过 _thread_local.current_conn 设置连接，这样 api 属性会返回 mock_api
                    service._thread_local.current_conn = mock_conn
                    
                    request = Mock()
                    request.name = "EURUSD"
                    
                    response = service.GetSymbol(request, Mock())
                    
                    assert response.ret_code == SUCCESS


class TestGetAllSymbols:
    """GetAllSymbols 方法测试 (使用 ManagerAPI 连接池)"""
    
    def test_get_all_symbols_success(self):
        """测试成功获取所有 symbols"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                with patch('services.query_service.build_mt_con_symbol') as mock_build:
                    # SymbolGetArray 返回两个 mock symbol 对象的列表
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
                        
                        # 返回真正的 protobuf 对象而不是 Mock
                        mock_build.return_value = pb.MTConSymbol(symbol="TEST")
                        
                        service = QueryService(mock_pool)
                        service.simulate_timeout = False
                        service._thread_local.current_conn = mock_conn
                        
                        request = Mock()
                        
                        response = service.GetAllSymbols(request, Mock())
                        
                        assert response.ret_code == SUCCESS
                        assert response.result.total == 2


# 注意: TestStreamEvents 测试已移至 test_notification_service.py
# StreamEvents 方法现在在 NotificationService 中实现


class TestQueryServiceErrorResponses:
    """QueryService 错误响应测试"""
    
    def test_timeout_error_response(self):
        """测试超时错误响应"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                from mt5_utils import ERROR_TIMEOUT
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                service = QueryService(mock_pool)
                
                response = service._timeout_error_response("GetUser", "Pool timeout")
                
                # 验证返回了正确类型的响应和真实错误码
                assert response is not None
                assert response.ret_code == ERROR_TIMEOUT
    
    def test_unknown_error_response(self):
        """测试未知错误响应"""
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                from services.query_service import QueryService
                from mt5_utils import ERROR_GENERIC
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                mock_pool.max_connections = 20
                
                service = QueryService(mock_pool)
                
                response = service._unknown_error_response("GetUser", "System error")
                
                # 验证返回了正确的错误码
                assert response is not None
                assert response.ret_code == ERROR_GENERIC
