"""MT5 汇总统计和报表服务

提供账户汇总、货币汇总、日报、报表等功能
"""
import logging
import os
import threading
import time
from typing import Optional
from datetime import datetime, timedelta

import grpc
import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService
from connection_pool import MT5ConnectionPool
from mt5_singleflight import Singleflight
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError

logger = logging.getLogger(__name__)

# 汇总类接口结果缓存 TTL（秒）。全量统计对 MT5 是重操作，
# 结果按分钟级新鲜度足够，缓存 + singleflight 保证同一时刻至多一次全量查询
REPORT_CACHE_TTL = float(os.environ.get("MT5_REPORT_CACHE_TTL", "60"))

# UserAccountGetByLogins 单批大小
ACCOUNT_BATCH_SIZE = 500

# GenerateReport DealGet 最大查询范围（秒），超范围钳制
MAX_DEAL_QUERY_RANGE = int(os.environ.get("MT5_MAX_DEAL_RANGE_DAYS", "92")) * 86400


def get_current_timestamp():
    """获取当前时间戳（毫秒）"""
    return int(time.time() * 1000)


class ReportsService(BaseService, rpc.MT5ManagerServicer):
    """MT5 报表和汇总服务
    
    包含的方法:
    - GetAccountSummary: 获取账户汇总统计
    - GetCurrencySummary: 获取货币汇总
    - GetDailyReport: 获取日报
    - GenerateReport: 生成自定义报表
    - GetSpreadConfig: 获取点差配置
    - UpdateSpread: 更新点差
    - GetJournalLogs: 查询服务器日志
    - GetMarketSummary: 获取市场汇总 (替代 Brokeree /summary API)
    """
    
    METHODS = [
        "GetAccountSummary",
        "GetCurrencySummary",
        "GetDailyReport",
        "GenerateReport",
        "GetJournalLogs",
        "GetMarketSummary",
    ]

    def __init__(self, pool):
        super().__init__(pool)
        self._flight = Singleflight()
        self._report_cache = {}  # key -> (expiry_ts, response)
        self._report_cache_lock = threading.Lock()

    def _cached_report(self, key: str, compute):
        """缓存 + singleflight 包裹全量统计类接口

        全量统计一次要扫整个 MT5 用户表，并发/高频调用会直接压垮 MT5。
        同一 key 并发只执行一次，成功结果缓存 REPORT_CACHE_TTL 秒。
        """
        now = time.time()
        with self._report_cache_lock:
            hit = self._report_cache.get(key)
            if hit and now < hit[0]:
                return hit[1]

        def _do():
            resp = compute()
            if getattr(resp, 'ret_code', -1) == 0:
                with self._report_cache_lock:
                    self._report_cache[key] = (time.time() + REPORT_CACHE_TTL, resp)
            return resp

        return self._flight.do(f"report:{key}", _do)

    def _fetch_users(self, conn, group_mask: str = "*"):
        """批式获取用户列表

        优先 UserRequestByGroup（一次 DLL 调用），仅当批量 API 不存在时
        退回 UserTotal/UserNext 逐条遍历（N+1，重负载）。
        """
        if conn.api.has_real_method('UserRequestByGroup'):
            users = mt5_call_with_timeout(
                lambda: conn.api.UserRequestByGroup(group_mask or "*"),
                timeout=30,
                operation="UserRequestByGroup"
            )
            return list(users) if users else []

        logger.warning("UserRequestByGroup not available, falling back to UserTotal/UserNext scan")
        users = []
        total = mt5_call_with_timeout(
            lambda: conn.api.UserTotal(),
            timeout=10,
            operation="UserTotal"
        )
        for i in range(total):
            try:
                user = mt5_call_with_timeout(
                    lambda idx=i: conn.api.UserNext(idx),
                    timeout=10,
                    operation="UserNext"
                )
            except MT5TimeoutError:
                # 超时说明连接已污染，必须中止整个遍历（避免上千次连续超时）
                raise
            except Exception:
                continue
            if user:
                users.append(user)
        return users

    def _fetch_accounts(self, conn, logins):
        """批式获取账户列表

        优先 UserAccountGetByLogins 分批（每批 ACCOUNT_BATCH_SIZE），
        仅当批量 API 不存在时退回逐条 UserAccountGet。
        """
        accounts = []
        if conn.api.has_real_method('UserAccountGetByLogins'):
            for i in range(0, len(logins), ACCOUNT_BATCH_SIZE):
                chunk = list(logins[i:i + ACCOUNT_BATCH_SIZE])
                batch = mt5_call_with_timeout(
                    lambda c=chunk: conn.api.UserAccountGetByLogins(c),
                    timeout=30,
                    operation="UserAccountGetByLogins"
                )
                if batch:
                    accounts.extend(batch)
            return accounts

        logger.warning("UserAccountGetByLogins not available, falling back to per-login UserAccountGet")
        for login in logins:
            try:
                account = mt5_call_with_timeout(
                    lambda l=login: conn.api.UserAccountGet(l),
                    timeout=10,
                    operation="UserAccountGet"
                )
                if account:
                    accounts.append(account)
            except MT5TimeoutError:
                raise
            except Exception:
                continue
        return accounts

    def GetAccountSummary(self, request, context):
        """获取账户汇总统计

        统计所有账户的:
        - 总余额
        - 总权益
        - 总保证金
        - 总浮动盈亏
        - 账户数量
        """
        return self._cached_report(
            f"account_summary:{request.group or '*'}",
            lambda: self._get_account_summary_impl(request)
        )

    def _get_account_summary_impl(self, request):
        try:
            with self._pool.get_connection() as conn:
                logger.info("Getting account summary (group: %s)", request.group or "all")

                # 使用 MT5 SummaryGet 或 SummaryGetAll
                try:
                    # 方式1: 使用 SummaryGet (如果可用)
                    summary = mt5_call_with_timeout(
                        lambda: conn.api.SummaryGet(),
                        timeout=10,
                        operation="SummaryGet"
                    )

                    return pb.AccountSummaryResponse(
                        ret_code=0,
                        ret_msg="Account summary retrieved",
                        summary=pb.AccountSummary(
                            total_balance=getattr(summary, 'balance', 0.0),
                            total_equity=getattr(summary, 'equity', 0.0),
                            total_margin=getattr(summary, 'margin', 0.0),
                            total_free_margin=getattr(summary, 'margin_free', 0.0),
                            total_profit=getattr(summary, 'profit', 0.0),
                            account_count=getattr(summary, 'users', 0),
                        )
                    )
                except AttributeError:
                    # 方式2: 批式统计（UserRequestByGroup + UserAccountGetByLogins，
                    # 代替 UserTotal/UserNext/UserAccountGet 的 N+1 逐条 DLL 调用）
                    logger.debug("SummaryGet not available, calculating via batch APIs")

                    users = self._fetch_users(conn, request.group or "*")
                    if request.group:
                        users = [u for u in users if getattr(u, 'Group', None) == request.group]
                    logins = [u.Login for u in users if getattr(u, 'Login', 0)]

                    total_balance = 0.0
                    total_equity = 0.0
                    total_margin = 0.0
                    total_profit = 0.0

                    for account in self._fetch_accounts(conn, logins):
                        total_balance += getattr(account, 'Balance', 0.0)
                        total_equity += getattr(account, 'Equity', 0.0)
                        total_margin += getattr(account, 'Margin', 0.0)
                        total_profit += getattr(account, 'Profit', 0.0)

                    total_free_margin = total_equity - total_margin

                    return pb.AccountSummaryResponse(
                        ret_code=0,
                        ret_msg=f"Account summary calculated for {len(users)} accounts",
                        summary=pb.AccountSummary(
                            total_balance=total_balance,
                            total_equity=total_equity,
                            total_margin=total_margin,
                            total_free_margin=total_free_margin,
                            total_profit=total_profit,
                            account_count=len(users),
                        )
                    )

        except Exception as e:
            logger.error("Get account summary failed: %s", e, exc_info=True)
            return pb.AccountSummaryResponse(
                ret_code=-1,
                ret_msg=f"Get account summary failed: {str(e)}"
            )
    
    def GetCurrencySummary(self, request, context):
        """获取货币汇总

        按货币统计:
        - 总余额
        - 账户数量
        """
        return self._cached_report(
            "currency_summary",
            lambda: self._get_currency_summary_impl(request)
        )

    def _get_currency_summary_impl(self, request):
        try:
            with self._pool.get_connection() as conn:
                logger.info("Getting currency summary")

                # 批式：一次拿全部用户，账户余额分批拿，按用户组推断货币统计
                currency_stats = {}  # {currency: {'balance': 0.0, 'count': 0}}

                users = self._fetch_users(conn, "*")
                group_by_login = {}
                for user in users:
                    login = getattr(user, 'Login', 0)
                    if login:
                        group_by_login[login] = str(getattr(user, 'Group', ''))

                balance_by_login = {}
                for account in self._fetch_accounts(conn, list(group_by_login.keys())):
                    login = getattr(account, 'Login', 0)
                    if login:
                        balance_by_login[login] = float(getattr(account, 'Balance', 0.0))

                for login, group in group_by_login.items():
                    # 从用户组推断货币（MT5组名通常包含货币信息），如 "demo\USD"
                    currency = self._extract_currency_from_group(group)

                    if currency not in currency_stats:
                        currency_stats[currency] = {
                            'balance': 0.0,
                            'count': 0,
                        }

                    currency_stats[currency]['balance'] += balance_by_login.get(login, 0.0)
                    currency_stats[currency]['count'] += 1

                # 转换为 protobuf 格式
                stats_list = []
                for currency, stats in currency_stats.items():
                    stats_list.append(pb.GetCurrencySummaryResponse.CurrencyStats(
                        currency=currency,
                        total_balance=stats['balance'],
                        account_count=stats['count'],
                    ))

                logger.info("Currency summary: %d currencies, %d total accounts",
                           len(stats_list), sum(s['count'] for s in currency_stats.values()))

                return pb.GetCurrencySummaryResponse(
                    ret_code=0,
                    ret_msg=f"Currency summary retrieved ({len(stats_list)} currencies)",
                    time_now=int(datetime.now().timestamp()),
                    result=pb.GetCurrencySummaryResponse.Result(stats=stats_list)
                )

        except Exception as e:
            logger.error("Get currency summary failed: %s", e, exc_info=True)
            return pb.GetCurrencySummaryResponse(
                ret_code=-1,
                ret_msg=f"Get currency summary failed: {str(e)}",
                time_now=int(datetime.now().timestamp()),
            )
    
    def _extract_currency_from_group(self, group: str) -> str:
        """从用户组名称提取货币代码
        
        MT5组名通常包含货币信息，如:
        - "demo\\USD" -> "USD"
        - "real\\EUR" -> "EUR" 
        - "demo_usd" -> "USD"
        - "real-eur" -> "EUR"
        
        如果无法识别，默认返回 "USD"
        """
        if not group:
            return "USD"
        
        # 常见货币列表
        currencies = ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "CAD", "NZD", "HKD", "SGD", "CNY"]
        
        # 大写处理
        group_upper = group.upper()
        
        # 在组名中查找货币代码
        for curr in currencies:
            if curr in group_upper:
                return curr
        
        # 默认返回 USD
        return "USD"
    
    def GetDailyReport(self, request, context):
        """获取日报
        
        包含当日:
        - 新增账户数
        - 成交笔数
        - 成交量
        - 盈亏统计
        - 出入金统计
        """
        return self._cached_report(
            f"daily_report:{request.date or 'today'}",
            lambda: self._get_daily_report_impl(request)
        )

    def _get_daily_report_impl(self, request):
        try:
            with self._pool.get_connection() as conn:
                # 计算日期范围（当日）
                if request.date:
                    target_date = datetime.fromtimestamp(request.date)
                else:
                    target_date = datetime.now()

                start_of_day = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
                end_of_day = start_of_day + timedelta(days=1)

                logger.info("Getting daily report for %s", target_date.strftime("%Y-%m-%d"))

                # 统计成交
                from_time = int(start_of_day.timestamp())
                to_time = int(end_of_day.timestamp())

                deals_count = 0
                total_volume = 0.0
                total_profit = 0.0

                try:
                    # 获取当日成交
                    deals = mt5_call_with_timeout(
                        lambda: conn.api.DealGet(from_time, to_time),
                        timeout=30,
                        operation="DealGet"
                    )
                    if deals:
                        deals_count = len(deals)
                        for deal in deals:
                            total_volume += getattr(deal, 'Volume', 0.0)
                            total_profit += getattr(deal, 'Profit', 0.0)
                except MT5TimeoutError:
                    # 超时说明连接已污染，中止整个操作
                    raise
                except:
                    pass

                # 统计新增账户（批式全量用户，按注册时间过滤）
                new_accounts = 0
                try:
                    for user in self._fetch_users(conn, "*"):
                        if hasattr(user, 'Registration'):
                            if start_of_day.timestamp() <= user.Registration < end_of_day.timestamp():
                                new_accounts += 1
                except MT5TimeoutError:
                    # 超时中止整个操作，连接由 get_connection 销毁
                    raise
                except:
                    pass

                return pb.DailyReportResponse(
                    ret_code=0,
                    ret_msg=f"Daily report for {target_date.strftime('%Y-%m-%d')}",
                    report=pb.DailyReport(
                        date=int(target_date.timestamp()),
                        new_accounts=new_accounts,
                        deals_count=deals_count,
                        total_volume=total_volume,
                        total_profit=total_profit,
                        # 出入金需要从 deals 中过滤 DEAL_TYPE_BALANCE
                        deposits=0.0,
                        withdrawals=0.0,
                    )
                )

        except Exception as e:
            logger.error("Get daily report failed: %s", e, exc_info=True)
            return pb.DailyReportResponse(
                ret_code=-1,
                ret_msg=f"Get daily report failed: {str(e)}"
            )
    
    def GenerateReport(self, request, context):
        """生成自定义报表
        
        根据类型和参数生成不同的报表:
        - profit_loss: 盈亏报表
        - trading_volume: 交易量报表
        - commission: 佣金报表
        """
        # "from" is a Python keyword; protobuf stores it under "from_" at runtime
        from_time = getattr(request, "from_", None) or getattr(request, "from", 0)
        to_time = request.to
        # DealGet 是 MT5 服务器端全量成交扫描，范围钳制避免一次请求扫多年历史
        if to_time and to_time - from_time > MAX_DEAL_QUERY_RANGE:
            logger.warning("Report range %.1f days exceeds cap, clamping to %d days",
                          (to_time - from_time) / 86400, MAX_DEAL_QUERY_RANGE // 86400)
            from_time = to_time - MAX_DEAL_QUERY_RANGE
        logger.info("Generating report: type=%s, from=%s, to=%s",
                   request.report_type, from_time, to_time)
        
        try:
            with self._pool.get_connection() as conn:
                # 根据报表类型生成
                if request.report_type == "profit_loss":
                    # 盈亏报表
                    report_data = self._generate_profit_loss_report(
                        conn, from_time, to_time
                    )
                elif request.report_type == "trading_volume":
                    # 交易量报表
                    report_data = self._generate_volume_report(
                        conn, from_time, to_time
                    )
                else:
                    report_data = f"Report type '{request.report_type}' not implemented"

                return pb.GenerateReportResponse(
                    ret_code=0,
                    ret_msg="Report generated successfully",
                    time_now=get_current_timestamp(),
                    result=pb.GenerateReportResponse.Result(
                        report_id="",
                        data=report_data
                    )
                )

        except Exception as e:
            logger.error("Generate report failed: %s", e, exc_info=True)
            return pb.GenerateReportResponse(
                ret_code=-1,
                ret_msg=f"Generate report failed: {str(e)}",
                time_now=get_current_timestamp(),
            )
    
    def _generate_profit_loss_report(self, conn, from_time, to_time):
        """生成盈亏报表"""
        try:
            deals = mt5_call_with_timeout(
                lambda: conn.api.DealGet(from_time, to_time),
                timeout=30,
                operation="DealGet"
            )
            if not deals:
                return "No deals in specified period"

            total_profit = sum(getattr(d, 'Profit', 0.0) for d in deals)
            total_commission = sum(getattr(d, 'Commission', 0.0) for d in deals)

            return f"Profit/Loss Report:\nTotal Deals: {len(deals)}\nTotal Profit: {total_profit}\nTotal Commission: {total_commission}"
        except MT5TimeoutError:
            # 超时说明连接已污染，向上抛出由 get_connection 销毁连接
            raise
        except Exception as e:
            return f"Error generating report: {str(e)}"

    def _generate_volume_report(self, conn, from_time, to_time):
        """生成交易量报表"""
        try:
            deals = mt5_call_with_timeout(
                lambda: conn.api.DealGet(from_time, to_time),
                timeout=30,
                operation="DealGet"
            )
            if not deals:
                return "No deals in specified period"

            total_volume = sum(getattr(d, 'Volume', 0.0) for d in deals)

            return f"Volume Report:\nTotal Deals: {len(deals)}\nTotal Volume: {total_volume}"
        except MT5TimeoutError:
            raise
        except Exception as e:
            return f"Error generating report: {str(e)}"
    
    def GetJournalLogs(self, request, context):
        """查询服务器日志"""
        conn = None
        try:
            conn = self._pool.acquire()
            
            # proto 字段是 from 和 to，不是 from_time 和 to_time
            # 使用 getattr 兼容 Python 保留字 from
            from_ts = getattr(request, 'from', 0)
            to_ts = request.to
            
            logger.info("Getting journal logs: from=%s, to=%s, level=%s",
                       from_ts, to_ts, request.level)
            
            # MT5 可能提供日志查询API
            # 这里提供基本实现
            
            # 注意：实际的日志查询需要使用 MT5 Manager API 的相应方法
            logs = []
            
            return pb.JournalLogsResponse(
                ret_code=0,
                ret_msg=f"Journal logs retrieved ({len(logs)} entries)",
                logs=logs
            )
            
        except Exception as e:
            logger.error("Get journal logs failed: %s", e, exc_info=True)
            return pb.JournalLogsResponse(
                ret_code=-1,
                ret_msg=f"Get journal logs failed: {str(e)}"
            )
        finally:
            if conn:
                self._pool.release(conn)

    def GetMarketSummary(self, request, context):
        """获取市场热门品种汇总 - 按品种统计持仓信息
        
        替代 Brokeree /summary API，返回每个品种的:
        - 持仓客户数
        - 多头/空头总手数
        - 净持仓
        - 平均开仓价格
        - 浮动盈亏
        
        Args:
            request.symbol: 可选，指定品种过滤，空为全部
        """
        try:
            with self._pool.get_connection() as conn:
                api = conn.api

                symbol_filter = request.symbol if request.symbol else None
                logger.info("GetMarketSummary request (symbol=%s)", symbol_filter or "all")

                # 使用 PositionRequestByGroup("*") 获取所有用户的持仓
                # 然后按品种聚合统计
                positions = []
                try:
                    # 获取所有组的持仓 (使用通配符 "*")
                    positions = mt5_call_with_timeout(
                        lambda: api.PositionRequestByGroup("*"),
                        timeout=30,
                        operation="PositionRequestByGroup"
                    )
                    if positions is None:
                        positions = []
                    logger.info("GetMarketSummary: got %d positions from all groups", len(positions))
                except MT5TimeoutError:
                    # 超时说明连接已污染，中止整个操作，连接由 get_connection 销毁
                    raise
                except Exception as e:
                    logger.error("PositionRequestByGroup failed: %s", e)
                    positions = []
            
                # 按品种聚合统计
                symbol_stats = {}
                for pos in positions:
                    symbol = getattr(pos, 'Symbol', '')
                    if not symbol:
                        continue
                    if symbol_filter and symbol != symbol_filter:
                        continue
                
                    if symbol not in symbol_stats:
                        symbol_stats[symbol] = {
                            'clients': set(),
                            'buy_volume': 0,
                            'sell_volume': 0,
                            'buy_value': 0,  # price * volume (用于计算平均价)
                            'sell_value': 0,
                            'profit': 0,
                            'digits': getattr(pos, 'Digits', 5),
                        }
                
                    stats = symbol_stats[symbol]
                    login = getattr(pos, 'Login', 0)
                    if login:
                        stats['clients'].add(login)
                
                    # Volume 在 MT5 中是 lots * 10000
                    volume = float(getattr(pos, 'Volume', 0)) / 10000
                    price = float(getattr(pos, 'PriceOpen', 0))
                    action = getattr(pos, 'Action', 0)
                
                    # Action: 0 = Buy, 1 = Sell
                    if action == 0 or str(action) == 'POSITION_BUY':
                        stats['buy_volume'] += volume
                        stats['buy_value'] += price * volume
                    else:
                        stats['sell_volume'] += volume
                        stats['sell_value'] += price * volume
                
                    stats['profit'] += float(getattr(pos, 'Profit', 0))
            
                # 转换为响应格式
                summaries = []
                for symbol, stats in symbol_stats.items():
                    buy_avg = stats['buy_value'] / stats['buy_volume'] if stats['buy_volume'] > 0 else 0
                    sell_avg = stats['sell_value'] / stats['sell_volume'] if stats['sell_volume'] > 0 else 0
                
                    summaries.append(pb.SymbolSummary(
                        symbol=symbol,
                        digits=int(stats['digits']),
                        position_clients=len(stats['clients']),
                        volume_buy_clients=stats['buy_volume'],
                        volume_sell_clients=stats['sell_volume'],
                        volume_net=stats['buy_volume'] - stats['sell_volume'],
                        price_buy_clients=buy_avg,
                        price_sell_clients=sell_avg,
                        profit_clients=stats['profit'],
                        profit_full_clients=stats['profit'],
                        profit_uncovered=0,
                        profit_uncovered_full=0,
                    ))
            
                logger.info("GetMarketSummary success: %d symbols, %d total positions", len(summaries), len(positions))
                return pb.GetMarketSummaryResponse(
                    ret_code=0,
                    ret_msg="success",
                    time_now=int(datetime.now().timestamp()),
                    result=pb.GetMarketSummaryResponse.Result(data=summaries)
                )
            
        except Exception as e:
            logger.error("GetMarketSummary failed: %s", e, exc_info=True)
            return pb.GetMarketSummaryResponse(
                ret_code=-1,
                ret_msg=f"GetMarketSummary failed: {str(e)}",
                time_now=int(datetime.now().timestamp()),
                result=pb.GetMarketSummaryResponse.Result(data=[])
            )
