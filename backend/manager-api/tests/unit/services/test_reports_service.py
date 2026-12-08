"""ReportsService 单元测试"""
import pytest
from unittest.mock import Mock, patch, MagicMock


class TestReportsServiceInit:
    """ReportsService 初始化测试"""
    
    def test_init_with_pool(self):
        """测试使用连接池初始化"""
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_pool.stats.return_value = {}
            
            service = ReportsService(mock_pool)
            
            assert service._pool is mock_pool

    def test_methods_list(self):
        """测试 METHODS 列表定义"""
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
    """GetAccountSummary 方法测试"""
    
    def test_get_account_summary_success(self):
        """测试获取账户汇总成功"""
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_conn = Mock()
            mock_summary = Mock()
            mock_summary.balance = 10000.0
            mock_summary.equity = 10500.0
            mock_summary.margin = 1000.0
            mock_summary.margin_free = 9500.0
            mock_summary.profit = 500.0
            mock_summary.users = 100
            mock_conn.api.SummaryGet.return_value = mock_summary
            # get_connection 返回 context manager
            mock_context = MagicMock()
            mock_context.__enter__ = Mock(return_value=mock_conn)
            mock_context.__exit__ = Mock(return_value=False)
            mock_pool.get_connection.return_value = mock_context

            service = ReportsService(mock_pool)

            class MockRequest:
                group = ""

            response = service.GetAccountSummary(MockRequest(), Mock())

            assert response.ret_code == 0
            mock_context.__exit__.assert_called_once()

    def test_get_account_summary_exception(self):
        """测试获取账户汇总异常"""
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_pool.get_connection.side_effect = Exception("Connection failed")
            
            service = ReportsService(mock_pool)
            
            class MockRequest:
                group = ""
            
            response = service.GetAccountSummary(MockRequest(), Mock())
            
            assert response.ret_code == -1
            assert "failed" in response.ret_msg.lower()


class TestGetCurrencySummary:
    """GetCurrencySummary 方法测试"""
    
    def test_get_currency_summary_no_connection(self):
        """测试获取货币汇总 - 无连接"""
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            # get_connection 返回的连接为 None，触发异常路径
            mock_context = MagicMock()
            mock_context.__enter__ = Mock(return_value=None)
            mock_context.__exit__ = Mock(return_value=False)
            mock_pool.get_connection.return_value = mock_context

            service = ReportsService(mock_pool)

            response = service.GetCurrencySummary(Mock(), Mock())
            
            # 无连接应返回错误
            assert response.ret_code == -1


class TestGetDailyReport:
    """GetDailyReport 方法测试"""
    
    def test_get_daily_report_invalid_date(self):
        """测试获取日报 - 无效日期"""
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
                date = 0  # 无效日期
                group = ""
            
            response = service.GetDailyReport(InvalidRequest(), Mock())
            
            # 应返回响应（可能是空数据或错误）
            assert response is not None


class TestGetJournalLogs:
    """GetJournalLogs 方法测试"""
    
    def test_get_journal_logs_success(self):
        """测试获取日志成功"""
        with patch('services.reports_service.MT5ConnectionPool'):
            from services.reports_service import ReportsService
            
            mock_pool = Mock()
            mock_conn = Mock()
            mock_pool.acquire.return_value = mock_conn
            
            service = ReportsService(mock_pool)
            
            class MockRequest:
                from_time = 1704067200
                to_time = 1704153600
                filter = ""
                limit = 100
            
            response = service.GetJournalLogs(MockRequest(), Mock())
            
            # 应返回响应
            assert response is not None


class TestBatchUserFetch:
    """全量统计走批量 API（UserRequestByGroup/UserAccountGetByLogins），不再 N+1"""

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
        resp = service.GetCurrencySummary(Mock(), None)

        assert resp.ret_code == 0
        conn.api.UserRequestByGroup.assert_called_once()
        conn.api.UserAccountGetByLogins.assert_called_once()
        # 绝不允许退回 UserTotal/UserNext 逐条遍历
        conn.api.UserTotal.assert_not_called()
        conn.api.UserNext.assert_not_called()
        conn.api.UserAccountGet.assert_not_called()

        stats = {s.currency: s for s in resp.result.stats}
        assert stats['USD'].total_balance == 100.0
        assert stats['EUR'].total_balance == 200.0

    def test_currency_summary_cached(self):
        """TTL 内重复调用命中缓存，不再打 MT5"""
        service, conn = self._make_service()
        r1 = service.GetCurrencySummary(Mock(), None)
        r2 = service.GetCurrencySummary(Mock(), None)

        assert r1.ret_code == 0 and r2.ret_code == 0
        conn.api.UserRequestByGroup.assert_called_once()
