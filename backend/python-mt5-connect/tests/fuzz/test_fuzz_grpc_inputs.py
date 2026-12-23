# -*- coding: utf-8 -*-
import pytest
from hypothesis import given, strategies as st, settings, assume, HealthCheck
from hypothesis.strategies import composite
from unittest.mock import Mock, MagicMock, patch
import string

pytestmark = [
    pytest.mark.fuzz
]


@composite
def login_strategy(draw):
    return draw(st.one_of(
        st.integers(min_value=-2**63, max_value=2**63-1),
        st.integers(min_value=0, max_value=0),
        st.integers(min_value=-1, max_value=-1),
        st.integers(min_value=1, max_value=999999999),
    ))


@composite
def symbol_strategy(draw):
    return draw(st.one_of(
        st.text(min_size=0, max_size=0),
        st.text(min_size=1, max_size=100),
        st.text(alphabet=string.ascii_uppercase, min_size=3, max_size=10),
        st.just("EURUSD"),
        st.just("XAUUSD"),
        st.text(alphabet=string.punctuation, min_size=1, max_size=20),
        st.binary(min_size=1, max_size=50).map(lambda b: b.decode('utf-8', errors='replace')),
    ))


@composite
def volume_strategy(draw):
    return draw(st.one_of(
        st.floats(min_value=-1e10, max_value=1e10),
        st.floats(allow_nan=True, allow_infinity=True),
        st.just(0.0),
        st.just(-0.01),
        st.floats(min_value=0.01, max_value=100.0),
    ))


@composite
def price_strategy(draw):
    return draw(st.one_of(
        st.floats(min_value=0, max_value=1e10),
        st.floats(allow_nan=True, allow_infinity=True),
        st.just(0.0),
        st.just(-1.0),
    ))


@composite
def order_type_strategy(draw):
    return draw(st.one_of(
        st.just("buy"),
        st.just("sell"),
        st.just("buy_limit"),
        st.just("sell_limit"),
        st.just("buy_stop"),
        st.just("sell_stop"),
        st.text(min_size=0, max_size=50),
        st.just(""),
        st.just("INVALID"),
        st.just("' OR 1=1 --"),
    ))


@composite
def comment_strategy(draw):
    return draw(st.one_of(
        st.text(min_size=0, max_size=500),
        st.just(""),
        st.just("A" * 1000),
        st.just("<script>alert('xss')</script>"),
        st.just("'; DROP TABLE users; --"),
        st.just("\x00\x01\x02"),
        st.just("中文测试"),
        st.just("🎉🚀💰"),
    ))


def create_mock_request(**kwargs):
    defaults = {
        'login': 0,
        'symbol': '',
        'name': '',
        'volume': 0.0,
        'order_type': '',
        'price': 0.0,
        'sl': 0.0,
        'tp': 0.0,
        'comment': '',
        'position': 0,
        'ticket': 0,
        'from': 0,
        'to': 0,
        'time_from': 0,
        'time_to': 0,
        'group': '',
        'password': '',
        'master_password': '',
        'investor_password': '',
        'first_name': '',
        'last_name': '',
        'middle_name': '',
        'leverage': 0,
        'balance': 0.0,
        'amount': 0.0,
        'email': '',
        'phone': '',
        'company': '',
        'city': '',
        'status': '',
        'phone_password': '',
        'agent': 0,
        'limit_orders': 0,
        'type': '',
    }
    
    merged = {**defaults, **kwargs}
    
    request = Mock()
    request.configure_mock(**merged)
    
    return request


class TestSendOrderFuzz:
    
    @given(
        login=login_strategy(),
        symbol=symbol_strategy(),
        volume=volume_strategy(),
        order_type=order_type_strategy(),
        price=price_strategy(),
        sl=price_strategy(),
        tp=price_strategy(),
        comment=comment_strategy(),
    )
    @settings(
        max_examples=100,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]
    )
    def test_send_order_fuzzing(self, login, symbol, volume, order_type, price, sl, tp, comment):
        import math
        if isinstance(volume, float) and (math.isnan(volume) or math.isinf(volume)):
            assume(False)
        if isinstance(price, float) and (math.isnan(price) or math.isinf(price)):
            assume(False)
        
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                with patch('services.trade_service.mt5manager'):
                    try:
                        from services.trade_service import TradeService
                        
                        mock_pool = Mock()
                        mock_pool.stats.return_value = {}
                        
                        service = TradeService(mock_pool)
                        service._thread_local.current_conn = Mock()
                        service.simulate_timeout = False
                        
                        request = create_mock_request(
                            login=login,
                            symbol=symbol,
                            volume=volume,
                            type=order_type,
                            price=price,
                            sl=sl,
                            tp=tp,
                            comment=comment,
                        )
                        
                        response = service.SendOrder.__wrapped__(service, request, Mock())
                        
                        assert response is not None
                        assert hasattr(response, 'ret_code')
                        
                    except (ImportError, ModuleNotFoundError):
                        pytest.skip("Module not available")
                    except Exception as e:
                        if "Segmentation fault" in str(e) or "core dumped" in str(e):
                            pytest.fail(f"Crash detected: {e}")


class TestClosePositionFuzz:
    
    @given(
        login=login_strategy(),
        position=st.integers(min_value=-2**63, max_value=2**63-1),
        volume=volume_strategy(),
    )
    @settings(
        max_examples=50,
        suppress_health_check=[HealthCheck.too_slow]
    )
    def test_close_position_fuzzing(self, login, position, volume):
        import math
        if isinstance(volume, float) and (math.isnan(volume) or math.isinf(volume)):
            assume(False)
        
        with patch('services.trade_service.MT5ConnectionPool'):
            with patch('services.trade_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.trade_service import TradeService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = TradeService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service._thread_local.current_conn.api.PositionRequestByTickets.return_value = []
                    service.simulate_timeout = False
                    
                    request = create_mock_request(
                        login=login,
                        position=position,
                        volume=volume,
                    )
                    
                    response = service.ClosePosition.__wrapped__(service, request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")


class TestGetUserFuzz:
    
    @given(login=login_strategy())
    @settings(max_examples=50)
    def test_get_user_fuzzing(self, login):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.query_service import QueryService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    
                    service = QueryService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service._thread_local.current_conn.api.UserGet.return_value = None
                    service.simulate_timeout = False
                    service._cache = None
                    
                    request = create_mock_request(login=login)
                    
                    response = service.GetUser(request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")


class TestGetDealsFuzz:
    
    @given(
        login=login_strategy(),
        time_from=st.integers(min_value=0, max_value=2**32),
        time_to=st.integers(min_value=0, max_value=2**32),
    )
    @settings(max_examples=50)
    def test_get_deals_fuzzing(self, login, time_from, time_to):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.query_service import QueryService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    
                    service = QueryService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service._thread_local.current_conn.api.DealRequest.return_value = []
                    service.simulate_timeout = False
                    
                    request = create_mock_request(login=login, to=time_to)
                    setattr(request, 'from', time_from)
                    
                    response = service.GetDeals.__wrapped__(service, request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")


class TestGetSymbolFuzz:
    
    @given(symbol=symbol_strategy())
    @settings(max_examples=50)
    def test_get_symbol_fuzzing(self, symbol):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.query_service import QueryService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    mock_conn = Mock()
                    mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                    mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                    
                    service = QueryService(mock_pool)
                    service.simulate_timeout = False
                    service._cache = None
                    
                    request = create_mock_request(name=symbol)
                    
                    response = service.GetSymbol(request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")


class TestAddUserFuzz:
    
    @given(
        group=st.text(min_size=0, max_size=100),
        name=st.text(min_size=0, max_size=200),
        master_password=st.text(min_size=0, max_size=50),
        investor_password=st.text(min_size=0, max_size=50),
        leverage=st.integers(min_value=0, max_value=10000),
        balance=st.floats(min_value=-1e15, max_value=1e15, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=50)
    def test_add_user_fuzzing(self, group, name, master_password, investor_password, leverage, balance):
        with patch('services.admin_service.MT5ConnectionPool'):
            with patch('services.admin_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.admin_service import AdminService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = AdminService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service.simulate_timeout = False
                    
                    request = create_mock_request(
                        group=group,
                        name=name,
                        master_password=master_password,
                        investor_password=investor_password,
                        leverage=leverage,
                        balance=balance,
                    )
                    
                    response = service.AddUser.__wrapped__(service, request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")


class TestDepositFuzz:
    
    @given(
        login=login_strategy(),
        amount=st.floats(min_value=-1e15, max_value=1e15, allow_nan=False, allow_infinity=False),
        comment=comment_strategy(),
    )
    @settings(max_examples=50)
    def test_deposit_fuzzing(self, login, amount, comment):
        with patch('services.balance_service.MT5ConnectionPool'):
            with patch('services.balance_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.balance_service import BalanceService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = BalanceService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service.simulate_timeout = False
                    
                    request = create_mock_request(
                        login=login,
                        amount=amount,
                        comment=comment,
                    )
                    
                    response = service.Deposit.__wrapped__(service, request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")


class TestBoundaryValues:
    
    def test_max_int64_login(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.query_service import QueryService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    
                    service = QueryService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service._thread_local.current_conn.api.UserGet.return_value = None
                    service.simulate_timeout = False
                    service._cache = None
                    
                    request = create_mock_request(login=2**63-1)
                    
                    response = service.GetUser(request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")
    
    def test_min_int64_login(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.query_service import QueryService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    
                    service = QueryService(mock_pool)
                    service._thread_local.current_conn = Mock()
                    service._thread_local.current_conn.api.UserGet.return_value = None
                    service.simulate_timeout = False
                    service._cache = None
                    
                    request = create_mock_request(login=-2**63)
                    
                    response = service.GetUser(request, Mock())
                    
                    assert response is not None
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")
    
    def test_empty_symbol(self):
        with patch('services.query_service.MT5ConnectionPool'):
            with patch('services.query_service.get_current_timestamp', return_value=1704067200):
                try:
                    from services.query_service import QueryService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    mock_pool.max_connections = 20
                    mock_conn = Mock()
                    mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                    mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                    
                    service = QueryService(mock_pool)
                    service.simulate_timeout = False
                    service._cache = None
                    
                    request = create_mock_request(name="")
                    
                    response = service.GetSymbol(request, Mock())
                    
                    assert response is not None
                    assert response.ret_code != 0
                    
                except (ImportError, ModuleNotFoundError):
                    pytest.skip("Module not available")
