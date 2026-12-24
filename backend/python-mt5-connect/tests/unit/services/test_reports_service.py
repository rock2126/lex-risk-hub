import pytest
from unittest.mock import Mock, patch, MagicMock


class TestReportsServiceInit:
    
    def test_init_with_pool(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = ReportsService(mock_pool)
            
            assert service._pool is mock_pool

    def test_methods_list(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            expected_methods = [
                "GetAccountSummary",
                "GetCurrencySummary",
                "GetDailyReport",
                "GenerateReport",
                "GetJournalLogs",
                "GetMarketSummary",
            ]
            
            assert ReportsService.METHODS == expected_methods


class TestGetAccountSummary:
    
    def test_get_account_summary_success(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_conn = Mock()
            mock_conn.api.UserAccountRequestArray.return_value = [
                Mock(Login=1, Balance=10000, Equity=10500, Margin=1000, MarginFree=9500, Profit=500)
            ]
            mock_conn.api.PositionRequestByGroup.return_value = [Mock(Login=1)]
            mock_context = MagicMock()
            mock_context.__enter__ = Mock(return_value=mock_conn)
            mock_context.__exit__ = Mock(return_value=False)
            mock_pool.get_connection.return_value = mock_context

            service = ReportsService(mock_pool)

            class MockRequest:
                group = ""

            response = service.GetAccountSummary(MockRequest(), Mock())

            assert response.ret_code == 0
            assert response.result.total_accounts == 1
            assert response.result.total_equity == 10500
            assert response.result.active_positions == 1
            assert response.result.total_margin_free == 9500
            mock_context.__exit__.assert_called_once()

    def test_get_account_summary_exception(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_pool.get_connection.side_effect = Exception("Connection failed")
            
            service = ReportsService(mock_pool)
            
            class MockRequest:
                group = ""
            
            response = service.GetAccountSummary(MockRequest(), Mock())
            
            assert response.ret_code != 0
            assert "failed" in response.ret_msg.lower()


class TestGetCurrencySummary:
    
    def test_get_currency_summary_no_connection(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_context = MagicMock()
            mock_context.__enter__ = Mock(return_value=None)
            mock_context.__exit__ = Mock(return_value=False)
            mock_pool.get_connection.return_value = mock_context

            service = ReportsService(mock_pool)

            response = service.GetCurrencySummary(Mock(group=""), Mock())
            
            assert response.ret_code != 0


class TestGetDailyReport:
    
    def test_get_daily_report_invalid_date(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_conn = MagicMock()
            mock_context = MagicMock()
            mock_context.__enter__ = Mock(return_value=mock_conn)
            mock_context.__exit__ = Mock(return_value=False)
            mock_pool.get_connection.return_value = mock_context

            service = ReportsService(mock_pool)

            class InvalidRequest:
                date = 0
                group = ""
            
            response = service.GetDailyReport(InvalidRequest(), Mock())
            
            assert response is not None


class TestGetJournalLogs:
    
    def test_get_journal_logs_success(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_conn = Mock()
            mock_pool.acquire.return_value = mock_conn
            
            service = ReportsService(mock_pool)
            
            class MockRequest:
                from_time = 1704067200
                to_time = 1704153600
                level = ""
                limit = 100
            
            response = service.GetJournalLogs(MockRequest(), Mock())
            
            assert response is not None


class TestBatchUserFetch:

    def _make_service(self):
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService

            mock_pool = Mock()
            service = ReportsService(mock_pool)

            u1 = Mock(); u1.Login = 1001; u1.Group = 'demo\\USD'
            u2 = Mock(); u2.Login = 1002; u2.Group = 'demo\\EUR'
            a1 = Mock(); a1.Login = 1001; a1.Balance = 100.0
            a2 = Mock(); a2.Login = 1002; a2.Balance = 200.0

            mock_conn = Mock()
            mock_conn.api.UserRequestByGroup.return_value = [u1, u2]
            mock_conn.api.UserAccountGetByLogins.return_value = [a1, a2]

            ctx = MagicMock()
            ctx.__enter__ = Mock(return_value=mock_conn)
            ctx.__exit__ = Mock(return_value=False)
            mock_pool.get_connection.return_value = ctx
            return service, mock_conn

    def test_currency_summary_uses_batch_apis(self):
        service, conn = self._make_service()
        resp = service.GetCurrencySummary(Mock(group=""), None)

        assert resp.ret_code == 0
        conn.api.UserRequestByGroup.assert_called_once()
        conn.api.UserAccountGetByLogins.assert_called_once()
        conn.api.UserTotal.assert_not_called()
        conn.api.UserNext.assert_not_called()
        conn.api.UserAccountGet.assert_not_called()

        stats = {s.currency: s for s in resp.result.stats}
        assert stats['USD'].total_balance == 100.0
        assert stats['EUR'].total_balance == 200.0

    def test_currency_summary_cached(self):
        service, conn = self._make_service()
        r1 = service.GetCurrencySummary(Mock(group=""), None)
        r2 = service.GetCurrencySummary(Mock(group=""), None)

        assert r1.ret_code == 0 and r2.ret_code == 0
        conn.api.UserRequestByGroup.assert_called_once()
