"""MT5 服务模块

按功能拆分的 gRPC 服务 (根据 SERVICE_SPLIT_ARCHITECTURE.md 文档):
- TradeService: 交易相关操作 (SendOrder, ClosePosition, UpdateOrder, RequestFirst, RequestLock 等)
- BalanceService: 资金操作 (Deposit, Withdraw, CreditDeposit, CreditWithdraw)
- QueryService: 查询相关操作 (GetUser, GetAccount, GetPositions, TotalRequest 等)
- AdminService: 用户和品种管理 (AddUser, UpdateUser, CreateOrUpdateSymbol, DeleteSymbol)
- AsyncTradeService: 异步交易操作 (BatchClosePositions, CopyTrade 等)
- NotificationService: 通知服务 (订单通知、成交通知、持仓通知、配置通知、StreamEvents 等)
- QuotesService: 行情服务 (K线、Tick、SubscribeQuotes 等)
- MonitoringService: 监控服务 (在线用户、系统指标、健康检查)
- ConfigService: 配置管理服务 (服务器配置、假期、路由等)
- ReportsService: 报表服务 (账户汇总、日报、自定义报表等)
"""

from .base_service import BaseService
from .trade_service import TradeService
from .balance_service import BalanceService
from .query_service import QueryService
from .admin_service import AdminService
from .async_trade_service import AsyncTradeService
from .notification_service import NotificationService
from .quotes_service import QuotesService
from .monitoring_service import MonitoringService
from .config_service import ConfigService
from .reports_service import ReportsService

__all__ = [
    "BaseService",
    "TradeService",
    "BalanceService",
    "QueryService",
    "AdminService",
    "AsyncTradeService",
    "NotificationService",
    "QuotesService",
    "MonitoringService",
    "ConfigService",
    "ReportsService",
]
