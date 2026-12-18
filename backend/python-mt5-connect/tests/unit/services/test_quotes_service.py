"""QuotesService 单元测试

测试行情服务的功能:
- K 线数据: GetKlines, GetHistoryKlines
- Tick 数据: GetTicks, GetTickStat
- 报价数据: GetLatestQuote, GetLatestQuotes
- 实时行情: SubscribeQuotes (流式)
"""
import pytest
from unittest.mock import Mock, patch, MagicMock


def test_chart_arguments_keep_naive_utc():
    from datetime import datetime
    from services.quotes_service import _sdk_utc

    assert _sdk_utc(0) == datetime(1970, 1, 1)
    assert _sdk_utc(86400.5) == datetime(1970, 1, 2, 0, 0, 0, 500000)


class TestQuotesServiceInit:
    """QuotesService 初始化测试"""
    
    def test_init_with_pool(self):
        """测试使用连接池初始化"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = QuotesService(mock_pool)
                
                assert service._pool is mock_pool
    
    def test_methods_list(self):
        """测试 METHODS 列表定义"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = QuotesService(mock_pool)
                
                assert len(service.METHODS) == 7
                assert "GetKlines" in service.METHODS
                assert "GetHistoryKlines" in service.METHODS
                assert "GetTicks" in service.METHODS
                assert "GetLatestQuote" in service.METHODS
                assert "GetLatestQuotes" in service.METHODS
                assert "GetTickStat" in service.METHODS
                assert "SubscribeQuotes" in service.METHODS


class TestGetTicks:
    """GetTicks 方法测试"""
    
    def test_get_ticks_invalid_symbol_empty(self):
        """测试空 symbol 参数 - 应返回错误"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, ERROR_INVALID_PARAM
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    class SimpleRequest:
                        symbol = ""
                        from_timestamp = 0
                        to_timestamp = 0
                        limit = 10
                        raw = False
                        
                    request = SimpleRequest()
                    response = service.GetTicks(request, Mock())
                    
                    # 空 symbol 应返回错误
                    assert response.ret_code == ERROR_INVALID_PARAM
                    assert "symbol" in response.ret_msg.lower()

    def test_get_ticks_from_cache(self):
        """测试从内存缓存获取最新行情"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    # 模拟内存中有行情数据
                    service.latest_quotes["EURUSD"] = (1.08550, 1.08560, 1704067100)
                    
                    class SimpleRequest:
                        symbol = "EURUSD"
                        from_timestamp = 0
                        to_timestamp = 0
                        limit = 10
                        raw = False
                        
                    request = SimpleRequest()
                    response = service.GetTicks(request, Mock())
                    
                    assert response.ret_code == SUCCESS
                    assert response.result is not None
                    assert len(response.result.data) == 1
                    assert response.result.data[0].bid == 1.08550
                    assert response.result.data[0].ask == 1.08560

    def test_get_ticks_no_data(self):
        """测试无数据时返回空列表"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    class SimpleRequest:
                        symbol = "XAUUSD"
                        from_timestamp = 0
                        to_timestamp = 0
                        limit = 10
                        raw = False
                        
                    request = SimpleRequest()
                    response = service.GetTicks(request, Mock())
                    
                    assert response.ret_code == SUCCESS
                    # 无数据，返回成功但 result 为空或 data 为空
                    assert response.result is None or len(response.result.data) == 0


class TestGetKlines:
    """GetKlines 方法测试"""
    
    def test_get_klines_invalid_symbol(self):
        """测试空 symbol 参数"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, ERROR_INVALID_PARAM
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    class SimpleRequest:
                        symbol = ""
                        interval = "1m"
                        from_timestamp = 0
                        to_timestamp = 0
                        limit = 100
                        
                    request = SimpleRequest()
                    response = service.GetKlines(request, Mock())
                    
                    assert response.ret_code == ERROR_INVALID_PARAM

    def test_get_klines_invalid_interval(self):
        """测试无效的 interval 参数 - 返回空结果"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    class SimpleRequest:
                        symbol = "EURUSD"
                        interval = "invalid"
                        from_timestamp = 0
                        to_timestamp = 0
                        limit = 100
                        
                    request = SimpleRequest()
                    response = service.GetKlines(request, Mock())
                    
                    # 无效 interval 返回成功但空数据（服务实现不校验 interval）
                    assert response.ret_code == SUCCESS
                    assert len(response.result.klines) == 0

    def test_get_klines_mt5_fallback_with_aggregation(self):
        """测试 ChartRequest fallback + M1 聚合成 H1"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    # 模拟 _get_history_klines_from_mt5 返回已聚合的 H1 数据
                    fake_h1 = [
                        {'time': 1704063600, 'open': 1.08, 'high': 1.09, 'low': 1.07, 'close': 1.085,
                         'volume': 1000, 'tick_volume': 500, 'spread': 1},
                    ]
                    service._get_history_klines_from_mt5 = Mock(return_value=fake_h1)
                    
                    class SimpleRequest:
                        symbol = "EURUSD"
                        interval = "1H"
                        from_timestamp = 0
                        to_timestamp = 0
                        limit = 100
                        
                    request = SimpleRequest()
                    response = service.GetKlines(request, Mock())
                    
                    assert response.ret_code == SUCCESS
                    assert len(response.result.klines) == 1
                    assert response.result.klines[0].open == 1.08
                    assert response.result.klines[0].high == 1.09
                    # 确认传了 interval_seconds=3600
                    service._get_history_klines_from_mt5.assert_called_once()
                    call_args = service._get_history_klines_from_mt5.call_args
                    assert call_args[0][3] == 3600  # interval_seconds


class TestAggregateKlines:
    """_aggregate_klines 方法测试"""
    
    def test_aggregate_m1_to_h1(self):
        """测试 M1 聚合成 H1"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                # 构造 60 个 M1 K 线 (一小时)
                m1_klines = []
                base_time = 1704067200  # 对齐到小时
                for i in range(60):
                    m1_klines.append({
                        'time': base_time + i * 60,
                        'open': 1.08 + i * 0.0001,
                        'high': 1.08 + i * 0.0001 + 0.0005,
                        'low': 1.08 + i * 0.0001 - 0.0003,
                        'close': 1.08 + (i + 1) * 0.0001,
                        'volume': 100,
                        'tick_volume': 50,
                        'spread': 1,
                    })
                
                result = service._aggregate_klines(m1_klines, 3600)
                
                assert len(result) == 1
                assert result[0]['time'] == base_time
                assert result[0]['open'] == m1_klines[0]['open']
                assert result[0]['close'] == m1_klines[-1]['close']
                assert result[0]['high'] == max(k['high'] for k in m1_klines)
                assert result[0]['low'] == min(k['low'] for k in m1_klines)
                assert result[0]['volume'] == 60 * 100

    def test_aggregate_m1_to_d1(self):
        """测试 M1 聚合成 D1"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                # 构造跨 2 天的 M1 K 线
                m1_klines = []
                day1_start = 1704067200  # 2024-01-01 00:00:00 UTC
                day2_start = day1_start + 86400
                
                # Day1: 3 个 M1
                for i in range(3):
                    m1_klines.append({
                        'time': day1_start + i * 60,
                        'open': 1.08, 'high': 1.09, 'low': 1.07, 'close': 1.085,
                        'volume': 100, 'tick_volume': 50, 'spread': 1,
                    })
                # Day2: 2 个 M1
                for i in range(2):
                    m1_klines.append({
                        'time': day2_start + i * 60,
                        'open': 1.09, 'high': 1.10, 'low': 1.08, 'close': 1.095,
                        'volume': 200, 'tick_volume': 80, 'spread': 2,
                    })
                
                result = service._aggregate_klines(m1_klines, 86400)
                
                assert len(result) == 2
                assert result[0]['time'] == day1_start
                assert result[1]['time'] == day2_start
                assert result[0]['volume'] == 300  # 3 * 100
                assert result[1]['volume'] == 400  # 2 * 200

    def test_aggregate_empty_input(self):
        """测试空输入"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                result = service._aggregate_klines([], 3600)
                assert result == []


class TestNegativeCache:
    """ChartRequest 负缓存测试"""
    
    def test_negative_cache_skips_mt5(self):
        """测试负缓存命中时跳过 MT5 请求"""
        import time as _time
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                # 手动设置负缓存（key 带请求窗口，未来 5 分钟内有效）
                key = ("COPPER", 1704067200 // 86400, 1704153600 // 86400)
                service._chart_empty_cache[key] = _time.time() + 300

                result = service._get_history_klines_from_mt5("COPPER", 1704067200, 1704153600)
                
                # 应直接返回空列表，不调用连接池
                assert result == []
                mock_pool.get_connection.assert_not_called()

    def test_negative_cache_expired_retries(self):
        """测试负缓存过期后重试 MT5"""
        import time as _time
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                # 设置已过期的负缓存（key 带请求窗口）
                key = ("COPPER", 1704067200 // 86400, 1704153600 // 86400)
                service._chart_empty_cache[key] = _time.time() - 1
                
                # Mock 连接池返回空结果
                mock_conn = Mock()
                mock_conn.api.ChartRequest.return_value = None
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                result = service._get_history_klines_from_mt5("COPPER", 1704067200, 1704153600)
                
                # 缓存已过期，应该重试 MT5
                assert result == []
                mock_pool.get_connection.assert_called_once()


class TestGetLatestQuote:
    """GetLatestQuote 方法测试"""
    
    def test_get_latest_quote_from_cache(self):
        """测试从缓存获取最新报价"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    # 模拟内存中有行情数据
                    service.latest_quotes["EURUSD"] = (1.08550, 1.08560, 1704067100)
                    
                    class SimpleRequest:
                        symbol = "EURUSD"
                        
                    request = SimpleRequest()
                    response = service.GetLatestQuote(request, Mock())
                    
                    assert response.ret_code == SUCCESS
                    assert response.result is not None
                    assert response.result.bid == 1.08550
                    assert response.result.ask == 1.08560

    def test_get_latest_quote_not_found(self):
        """测试品种无报价时返回错误"""
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
                    class SimpleRequest:
                        symbol = "UNKNOWN"
                        
                    request = SimpleRequest()
                    response = service.GetLatestQuote(request, Mock())
                    
                    # 无报价返回错误
                    assert response.ret_code != 0 or response.result is None


class TestKlineAggregator:
    """KlineAggregator 单元测试"""
    
    def test_add_tick_creates_new_kline(self):
        """测试添加 Tick 创建新 K 线"""
        from services.quotes_service import KlineAggregator
        
        aggregator = KlineAggregator(interval_seconds=60)
        
        # 添加一个 tick
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704067200)
        
        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 1
        assert klines[0].symbol == "EURUSD"
        assert klines[0].open == 1.08550
        assert klines[0].high == 1.08550
        assert klines[0].low == 1.08550
        assert klines[0].close == 1.08550
        assert klines[0].volume == 100
        
    def test_add_tick_updates_existing_kline(self):
        """测试添加 Tick 更新现有 K 线"""
        from services.quotes_service import KlineAggregator
        
        aggregator = KlineAggregator(interval_seconds=60)
        
        # 添加多个同一分钟的 tick
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704067200)
        aggregator.add_tick("EURUSD", 1.08600, 200, 1704067210)  # 高点
        aggregator.add_tick("EURUSD", 1.08500, 150, 1704067220)  # 低点
        aggregator.add_tick("EURUSD", 1.08580, 180, 1704067230)  # 收盘
        
        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 1
        assert klines[0].open == 1.08550
        assert klines[0].high == 1.08600
        assert klines[0].low == 1.08500
        assert klines[0].close == 1.08580
        assert klines[0].volume == 100 + 200 + 150 + 180
        assert klines[0].tick_count == 4
        
    def test_add_tick_creates_new_kline_for_new_interval(self):
        """测试新时间间隔创建新 K 线"""
        from services.quotes_service import KlineAggregator
        
        aggregator = KlineAggregator(interval_seconds=60)
        
        # 第一分钟的 tick
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704067200)
        # 第二分钟的 tick
        aggregator.add_tick("EURUSD", 1.08600, 200, 1704067260)
        
        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 2
        assert klines[0].timestamp == 1704067200
        assert klines[1].timestamp == 1704067260


class TestKlineRangeClamp:
    """_get_history_klines_from_mt5 时间范围钳制：单次请求不能让 MT5 扫任意年限的 M1"""

    def _make_service(self, captured):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)

                mock_conn = Mock()

                def _chart_request(symbol, from_dt, to_dt):
                    captured['from_dt'] = from_dt
                    captured['to_dt'] = to_dt
                    return []

                mock_conn.api.ChartRequest = _chart_request
                ctx = MagicMock()
                ctx.__enter__ = Mock(return_value=mock_conn)
                ctx.__exit__ = Mock(return_value=False)
                mock_pool.get_connection.return_value = ctx
                return service

    def test_range_clamped_to_cap(self):
        import time as _time
        from services.quotes_service import MAX_KLINE_QUERY_RANGE
        captured = {}
        service = self._make_service(captured)

        to_time = int(_time.time())
        from_time = 0  # 1970 年，56 年跨度
        service._get_history_klines_from_mt5("BTCUSD", from_time, to_time, 60)

        assert 'from_dt' in captured
        span = (captured['to_dt'] - captured['from_dt']).total_seconds()
        assert span <= MAX_KLINE_QUERY_RANGE + 1

    def test_range_within_cap_untouched(self):
        import time as _time
        captured = {}
        service = self._make_service(captured)

        to_time = int(_time.time())
        from_time = to_time - 3600  # 1 小时
        service._get_history_klines_from_mt5("BTCUSD", from_time, to_time, 60)

        span = (captured['to_dt'] - captured['from_dt']).total_seconds()
        assert abs(span - 3600) < 2


class TestWeeklyKline:
    """W1 周线支持测试"""

    def test_weekly_aggregator_aligns_to_monday(self):
        """周线聚合按周一 00:00 对齐(epoch 整除会落在周四)"""
        from services.quotes_service import KlineAggregator, WEEK_ALIGN_OFFSET_SECONDS

        aggregator = KlineAggregator(interval_seconds=604800, align_offset=WEEK_ALIGN_OFFSET_SECONDS)
        # 2024-01-03 (周三) 12:00:00 UTC
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704283200)

        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 1
        # 应对齐到 2024-01-01 (周一) 00:00:00 UTC
        assert klines[0].timestamp == 1704067200
        assert klines[0].timestamp % 604800 == WEEK_ALIGN_OFFSET_SECONDS % 604800

    def test_weekly_ticks_same_week_merge(self):
        """同一周内的 tick 聚合进同一根周线, 跨周开新 K 线"""
        from services.quotes_service import KlineAggregator, WEEK_ALIGN_OFFSET_SECONDS

        aggregator = KlineAggregator(interval_seconds=604800, align_offset=WEEK_ALIGN_OFFSET_SECONDS)
        aggregator.add_tick("EURUSD", 1.0, 1, 1704283200)   # 周三
        aggregator.add_tick("EURUSD", 1.1, 1, 1704369600)   # 周四(同周)
        aggregator.add_tick("EURUSD", 1.2, 1, 1704888000)   # 下周三

        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 2
        assert klines[0].high == 1.1
        assert klines[1].open == 1.2

    def test_get_klines_accepts_w1(self):
        """GetKlines 接受 W1/1W 周期不再报不支持"""
        from unittest.mock import Mock, patch
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService, ERROR_INVALID_PARAM

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)

                class SimpleRequest:
                    symbol = "EURUSD"
                    interval = "W1"
                    from_timestamp = 0
                    to_timestamp = 0
                    limit = 10

                # 内存无数据会走 MT5 fallback, mock 掉返回空
                with patch.object(service, '_get_history_klines_from_mt5', return_value=[]):
                    response = service.GetKlines(SimpleRequest(), Mock())
                assert response.ret_code != ERROR_INVALID_PARAM

    def test_aggregate_klines_weekly_monday_aligned(self):
        """_aggregate_klines 周线分组按周一对齐"""
        from unittest.mock import Mock, patch
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)

                m1 = [
                    {'time': 1704283200, 'open': 1.0, 'high': 1.2, 'low': 0.9, 'close': 1.1, 'volume': 1, 'tick_volume': 1, 'spread': 1},  # 周三
                    {'time': 1704888000, 'open': 2.0, 'high': 2.2, 'low': 1.9, 'close': 2.1, 'volume': 1, 'tick_volume': 1, 'spread': 1},  # 下周三
                ]
                out = service._aggregate_klines(m1, 604800)
                assert [k['time'] for k in out] == [1704067200, 1704672000]  # 两个周一


class TestStaleQuoteRefresh:
    """陈旧报价自愈测试"""

    def _make_service(self):
        from unittest.mock import Mock, patch
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                return QuotesService(mock_pool)

    def test_fresh_quote_not_refreshed(self):
        """未过陈旧阈值的报价不触发 TickLast"""
        import time as _time
        from services.quotes_service import get_mt5_tz
        service = self._make_service()
        server_now = int(_time.time() + get_mt5_tz().utcoffset(None).total_seconds())
        quote = (1.1, 1.2, server_now - 10)
        service._pool.get_connection = Mock(side_effect=AssertionError("should not call MT5"))
        assert service._maybe_refresh_stale_quote("EURUSD", quote) == quote

    def test_stale_quote_triggers_refresh(self):
        """超过陈旧阈值的报价经 TickLast 刷新并回写缓存"""
        import time as _time
        service = self._make_service()
        stale = (1.1, 1.2, int(_time.time()) - 86400)

        fresh_tick = Mock()
        fresh_tick.bid = 1.3
        fresh_tick.ask = 1.4
        fresh_tick.datetime = int(_time.time())

        conn = MagicMock()
        conn.api.TickLast.return_value = fresh_tick
        ctx = MagicMock()
        ctx.__enter__.return_value = conn
        service._pool.get_connection = Mock(return_value=ctx)

        got = service._maybe_refresh_stale_quote("EURUSD", stale)
        assert got == (1.3, 1.4, fresh_tick.datetime)
        assert service.latest_quotes["EURUSD"] == got

    def test_refresh_throttled_per_symbol(self):
        """同一 symbol 在最小间隔内只触发一次 TickLast"""
        import time as _time
        service = self._make_service()
        stale = (1.1, 1.2, int(_time.time()) - 86400)

        conn = MagicMock()
        conn.api.TickLast.return_value = None
        ctx = MagicMock()
        ctx.__enter__.return_value = conn
        service._pool.get_connection = Mock(return_value=ctx)

        service._maybe_refresh_stale_quote("EURUSD", stale)
        service._maybe_refresh_stale_quote("EURUSD", stale)
        assert service._pool.get_connection.call_count == 1


class TestChartEmptyNegativeCache:
    """ChartRequest 空结果负缓存按窗口生效(历史回扫不被投毒)"""

    def _make_service(self):
        from unittest.mock import Mock, patch
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                return QuotesService(mock_pool)

    def _conn_returning(self, bars):
        conn = MagicMock()
        conn.api.ChartRequest.return_value = bars
        ctx = MagicMock()
        ctx.__enter__.return_value = conn
        return ctx, conn

    def test_empty_window_does_not_poison_other_windows(self):
        """一个窗口空结果后, 另一个窗口的请求仍会打 MT5"""
        service = self._make_service()

        ctx, conn = self._conn_returning(None)  # 第一窗口: 空
        service._pool.get_connection = Mock(return_value=ctx)
        assert service._get_history_klines_from_mt5('EURUSD', 1700000000, 1700086400, 60) == []
        assert conn.api.ChartRequest.call_count == 1

        # 另一个窗口: 应继续请求 MT5, 不被上一窗口的负缓存拦截
        service._get_history_klines_from_mt5('EURUSD', 1700086400, 1700172800, 60)
        assert conn.api.ChartRequest.call_count == 2

    def test_same_window_hits_negative_cache(self):
        """同一窗口的重复请求命中负缓存, 不再打 MT5"""
        service = self._make_service()

        ctx, conn = self._conn_returning(None)
        service._pool.get_connection = Mock(return_value=ctx)
        assert service._get_history_klines_from_mt5('EURUSD', 1700000000, 1700086400, 60) == []
        assert service._get_history_klines_from_mt5('EURUSD', 1700000000, 1700086400, 60) == []
        assert conn.api.ChartRequest.call_count == 1
