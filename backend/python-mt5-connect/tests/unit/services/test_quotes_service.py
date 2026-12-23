import pytest
from unittest.mock import Mock, patch, MagicMock


def test_chart_arguments_keep_naive_utc():
    from datetime import datetime
    from services.quotes_service import _sdk_utc

    assert _sdk_utc(0) == datetime(1970, 1, 1)
    assert _sdk_utc(86400.5) == datetime(1970, 1, 2, 0, 0, 0, 500000)


class TestQuotesServiceInit:
    
    def test_init_with_pool(self):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                
                service = QuotesService(mock_pool)
                
                assert service._pool is mock_pool
    
    def test_methods_list(self):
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
    
    def test_get_ticks_invalid_symbol_empty(self):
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
                    
                    assert response.ret_code == ERROR_INVALID_PARAM
                    assert "symbol" in response.ret_msg.lower()

    def test_get_ticks_from_cache(self):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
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
                    assert response.result is None or len(response.result.data) == 0


class TestGetKlines:
    
    def test_get_klines_invalid_symbol(self):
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
                    
                    assert response.ret_code == SUCCESS
                    assert len(response.result.klines) == 0

    def test_get_klines_mt5_fallback_with_aggregation(self):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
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
                    service._get_history_klines_from_mt5.assert_called_once()
                    call_args = service._get_history_klines_from_mt5.call_args
                    assert call_args[0][3] == 3600


class TestAggregateKlines:
    
    def test_aggregate_m1_to_h1(self):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                m1_klines = []
                base_time = 1704067200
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
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                m1_klines = []
                day1_start = 1704067200
                day2_start = day1_start + 86400
                
                for i in range(3):
                    m1_klines.append({
                        'time': day1_start + i * 60,
                        'open': 1.08, 'high': 1.09, 'low': 1.07, 'close': 1.085,
                        'volume': 100, 'tick_volume': 50, 'spread': 1,
                    })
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
                assert result[0]['volume'] == 300
                assert result[1]['volume'] == 400

    def test_aggregate_empty_input(self):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                result = service._aggregate_klines([], 3600)
                assert result == []


class TestNegativeCache:
    
    def test_negative_cache_skips_mt5(self):
        import time as _time
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                key = ("COPPER", 1704067200 // 86400, 1704153600 // 86400)
                service._chart_empty_cache[key] = _time.time() + 300

                result = service._get_history_klines_from_mt5("COPPER", 1704067200, 1704153600)
                
                assert result == []
                mock_pool.get_connection.assert_not_called()

    def test_negative_cache_expired_retries(self):
        import time as _time
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)
                
                key = ("COPPER", 1704067200 // 86400, 1704153600 // 86400)
                service._chart_empty_cache[key] = _time.time() - 1
                
                mock_conn = Mock()
                mock_conn.api.ChartRequest.return_value = None
                mock_pool.get_connection.return_value.__enter__ = Mock(return_value=mock_conn)
                mock_pool.get_connection.return_value.__exit__ = Mock(return_value=False)
                
                result = service._get_history_klines_from_mt5("COPPER", 1704067200, 1704153600)
                
                assert result == []
                mock_pool.get_connection.assert_called_once()


class TestGetLatestQuote:
    
    def test_get_latest_quote_from_cache(self):
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                with patch('services.quotes_service.get_current_timestamp', return_value=1704067200):
                    from services.quotes_service import QuotesService, SUCCESS
                    
                    mock_pool = Mock()
                    mock_pool.stats.return_value = {}
                    
                    service = QuotesService(mock_pool)
                    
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
                    
                    assert response.ret_code != 0 or response.result is None


class TestKlineAggregator:
    
    def test_add_tick_creates_new_kline(self):
        from services.quotes_service import KlineAggregator
        
        aggregator = KlineAggregator(interval_seconds=60)
        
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
        from services.quotes_service import KlineAggregator
        
        aggregator = KlineAggregator(interval_seconds=60)
        
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704067200)
        aggregator.add_tick("EURUSD", 1.08600, 200, 1704067210)
        aggregator.add_tick("EURUSD", 1.08500, 150, 1704067220)
        aggregator.add_tick("EURUSD", 1.08580, 180, 1704067230)
        
        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 1
        assert klines[0].open == 1.08550
        assert klines[0].high == 1.08600
        assert klines[0].low == 1.08500
        assert klines[0].close == 1.08580
        assert klines[0].volume == 100 + 200 + 150 + 180
        assert klines[0].tick_count == 4
        
    def test_add_tick_creates_new_kline_for_new_interval(self):
        from services.quotes_service import KlineAggregator
        
        aggregator = KlineAggregator(interval_seconds=60)
        
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704067200)
        aggregator.add_tick("EURUSD", 1.08600, 200, 1704067260)
        
        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 2
        assert klines[0].timestamp == 1704067200
        assert klines[1].timestamp == 1704067260


class TestKlineRangeClamp:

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
        from_time = 0
        service._get_history_klines_from_mt5("BTCUSD", from_time, to_time, 60)

        assert 'from_dt' in captured
        span = (captured['to_dt'] - captured['from_dt']).total_seconds()
        assert span <= MAX_KLINE_QUERY_RANGE + 1

    def test_range_within_cap_untouched(self):
        import time as _time
        captured = {}
        service = self._make_service(captured)

        to_time = int(_time.time())
        from_time = to_time - 3600
        service._get_history_klines_from_mt5("BTCUSD", from_time, to_time, 60)

        span = (captured['to_dt'] - captured['from_dt']).total_seconds()
        assert abs(span - 3600) < 2


class TestWeeklyKline:

    def test_weekly_aggregator_aligns_to_monday(self):
        from services.quotes_service import KlineAggregator, WEEK_ALIGN_OFFSET_SECONDS

        aggregator = KlineAggregator(interval_seconds=604800, align_offset=WEEK_ALIGN_OFFSET_SECONDS)
        aggregator.add_tick("EURUSD", 1.08550, 100, 1704283200)

        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 1
        assert klines[0].timestamp == 1704067200
        assert klines[0].timestamp % 604800 == WEEK_ALIGN_OFFSET_SECONDS % 604800

    def test_weekly_ticks_same_week_merge(self):
        from services.quotes_service import KlineAggregator, WEEK_ALIGN_OFFSET_SECONDS

        aggregator = KlineAggregator(interval_seconds=604800, align_offset=WEEK_ALIGN_OFFSET_SECONDS)
        aggregator.add_tick("EURUSD", 1.0, 1, 1704283200)
        aggregator.add_tick("EURUSD", 1.1, 1, 1704369600)
        aggregator.add_tick("EURUSD", 1.2, 1, 1704888000)

        klines = aggregator.get_klines("EURUSD")
        assert len(klines) == 2
        assert klines[0].high == 1.1
        assert klines[1].open == 1.2

    def test_get_klines_accepts_w1(self):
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

                with patch.object(service, '_get_history_klines_from_mt5', return_value=[]):
                    response = service.GetKlines(SimpleRequest(), Mock())
                assert response.ret_code != ERROR_INVALID_PARAM

    def test_aggregate_klines_weekly_monday_aligned(self):
        from unittest.mock import Mock, patch
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService

                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                service = QuotesService(mock_pool)

                m1 = [
                    {'time': 1704283200, 'open': 1.0, 'high': 1.2, 'low': 0.9, 'close': 1.1, 'volume': 1, 'tick_volume': 1, 'spread': 1},
                    {'time': 1704888000, 'open': 2.0, 'high': 2.2, 'low': 1.9, 'close': 2.1, 'volume': 1, 'tick_volume': 1, 'spread': 1},
                ]
                out = service._aggregate_klines(m1, 604800)
                assert [k['time'] for k in out] == [1704067200, 1704672000]


class TestStaleQuoteRefresh:

    def _make_service(self):
        from unittest.mock import Mock, patch
        with patch('services.quotes_service.MT5ConnectionPool'):
            with patch('services.quotes_service.PUMPING_AVAILABLE', False):
                from services.quotes_service import QuotesService
                mock_pool = Mock()
                mock_pool.stats.return_value = {}
                return QuotesService(mock_pool)

    def test_fresh_quote_not_refreshed(self):
        import time as _time
        from services.quotes_service import get_mt5_tz
        service = self._make_service()
        server_now = int(_time.time() + get_mt5_tz().utcoffset(None).total_seconds())
        quote = (1.1, 1.2, server_now - 10)
        service._pool.get_connection = Mock(side_effect=AssertionError("should not call MT5"))
        assert service._maybe_refresh_stale_quote("EURUSD", quote) == quote

    def test_stale_quote_triggers_refresh(self):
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
        service = self._make_service()

        ctx, conn = self._conn_returning(None)
        service._pool.get_connection = Mock(return_value=ctx)
        assert service._get_history_klines_from_mt5('EURUSD', 1700000000, 1700086400, 60) == []
        assert conn.api.ChartRequest.call_count == 1

        service._get_history_klines_from_mt5('EURUSD', 1700086400, 1700172800, 60)
        assert conn.api.ChartRequest.call_count == 2

    def test_same_window_hits_negative_cache(self):
        service = self._make_service()

        ctx, conn = self._conn_returning(None)
        service._pool.get_connection = Mock(return_value=ctx)
        assert service._get_history_klines_from_mt5('EURUSD', 1700000000, 1700086400, 60) == []
        assert service._get_history_klines_from_mt5('EURUSD', 1700000000, 1700086400, 60) == []
        assert conn.api.ChartRequest.call_count == 1
