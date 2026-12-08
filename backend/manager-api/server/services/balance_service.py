"""MT5 资金操作服务

- Deposit / Withdraw: 余额操作
- CreditDeposit / CreditWithdraw: 信用操作

四个方法都支持以 comment 作为幂等键。
"""
import logging
from typing import Optional

import MT5Manager as mt5manager
import pb2 as pb

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC,
    ERROR_USER_NOT_FOUND,
    get_current_timestamp, get_mt5_error_code, get_mt5_error_message,
    get_mt5_tz, mt5_error,
)
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from cache import RedisCache, CacheKeys

logger = logging.getLogger(__name__)


def idempotency_window(now_epoch: float) -> tuple:
    """幂等检查的 DealRequest 时间窗（服务器本地时间轴）。

    MT5 的 deal.time 存在服务器本地 epoch（实测 dev 为 UTC+3，
    即 host_epoch + 10800），按主机 epoch 开窗永远查不到刚发生的
    交易，幂等保护会失效导致重复入金/出金。
    """
    offset = int(get_mt5_tz().utcoffset(None).total_seconds())
    to_time = int(now_epoch) + offset + 60
    return to_time - 660, to_time


class BalanceService(BaseService):
    """资金操作服务：出入金 / 信用增减"""

    METHODS = [
        "Deposit",
        "Withdraw",
        "CreditDeposit",
        "CreditWithdraw",
    ]

    def __init__(self, pool: MT5ConnectionPool, cache: Optional[RedisCache] = None):
        super().__init__(pool)
        self._cache = cache
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        logger.info("BalanceService initialized with %d methods, cache=%s", len(self.METHODS), cache_status)


    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
        response_map = {
            "Deposit": lambda: pb.DepositResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
            "Withdraw": lambda: pb.WithdrawResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
            "CreditDeposit": lambda: pb.CreditDepositResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
            "CreditWithdraw": lambda: pb.CreditWithdrawResponse(
                ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()

    def _unknown_error_response(self, method_name: str, error_msg: str):
        """生成未知错误响应"""
        response_map = {
            "Deposit": lambda: pb.DepositResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
            "Withdraw": lambda: pb.WithdrawResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
            "CreditDeposit": lambda: pb.CreditDepositResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
            "CreditWithdraw": lambda: pb.CreditWithdrawResponse(
                ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}",
                time_now=get_current_timestamp(), result=pb.AccountDetail(),
            ),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()

    # ========== 辅助方法 ==========

    def _invalidate_user_cache(self, login: int):
        """失效用户相关缓存（资金操作后调用）"""
        import datetime
        import time
        if self._cache and self._cache.enabled:
            try:
                self._cache.delete(CacheKeys.user(login))
                self._cache.delete(CacheKeys.account(login))
                self._cache.delete(CacheKeys.orders(login, "Opened"))
                self._cache.delete(CacheKeys.orders(login, "PendingOnly"))
                self._cache.delete(CacheKeys.positions(login))
                today_str = datetime.datetime.utcfromtimestamp(time.time()).strftime("%Y%m%d")
                self._cache.delete(CacheKeys.deals_daily(login, today_str))
                self._cache.delete(CacheKeys.orders_history_daily(login, today_str))
            except Exception as e:
                logger.warning("Failed to invalidate cache for login=%s: %s", login, e)

    def _check_deal_exists_by_comment(self, api, login: int, comment: str, deal_action: int,
                                       negative: bool = False):
        """检查是否已存在相同 comment 的交易（幂等性检查）

        Args:
            api: MT5 API 实例
            login: 用户登录ID
            comment: 交易备注（用作幂等键）
            deal_action: 交易类型 (DEAL_BALANCE / DEAL_CREDIT)
            negative: 资金方向。Deposit/CreditDeposit 为 False（deal 金额为正），
                Withdraw/CreditWithdraw 为 True——入金和出金同为 DEAL_BALANCE，
                不校验方向的话"入金 X 后用同 comment 出金"会被误判为已执行

        Returns:
            如果已存在返回 deal_id，检查超时返回 -1，否则返回 None
        """
        if not comment:
            return None

        try:
            import time as time_module
            from_time, to_time = idempotency_window(time_module.time())

            deals = mt5_call_with_timeout(
                lambda: api.DealRequest(login, from_time, to_time),
                timeout=15,  # 高负载时 MT5 较慢，给足够时间
                operation="DealRequest(idempotency_check)"
            )

            if not deals:
                return None

            for deal in deals:
                if deal.Comment != comment or deal.Action != deal_action:
                    continue
                profit = float(getattr(deal, "Profit", 0.0))
                if negative and profit > 0:
                    continue
                if not negative and profit < 0:
                    continue
                logger.warning(
                    "[IDEMPOTENT] Found existing deal: login=%s comment=%s deal_id=%s profit=%s",
                    login, comment, deal.Deal, profit
                )
                return deal.Deal

            return None

        except MT5TimeoutError:
            self._mark_conn_poisoned("timeout")
            logger.error("[IDEMPOTENT] Check timeout: login=%s comment=%s", login, comment)
            return -1
        except Exception as e:
            logger.warning("[IDEMPOTENT] Check failed: login=%s comment=%s err=%s", login, comment, e)
            return None

    # ========== 资金操作方法 ==========

    @with_pool_connection
    def Deposit(self, request, context):
        """充值"""
        logger.info("Deposit request login=%s amount=%s", request.login, request.amount)

        if request.login <= 0 or request.amount <= 0:
            return pb.DepositResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="login/amount 参数无效",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        api = self.api

        # 幂等性检查
        if request.comment:
            existing_deal_id = self._check_deal_exists_by_comment(
                api, request.login, request.comment,
                mt5manager.MTDeal.EnDealAction.DEAL_BALANCE
            )
            if existing_deal_id == -1:
                return pb.DepositResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg="幂等检查超时，请查询交易记录确认状态后再决定是否重试",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )
            if existing_deal_id:
                logger.info("[IDEMPOTENT] Deposit already executed: login=%s deal_id=%s", request.login, existing_deal_id)
                self._invalidate_user_cache(request.login)
                return pb.DepositResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"充值已完成 (幂等响应, deal_id={existing_deal_id})",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )

        try:
            # MT5 deal comment 只保留空格前的 ticket 部分，避免超出 31 字符限制
            mt5_comment_tag = (request.comment or "").split(" ")[0][:31]
            # LastError() 是模块全局状态，必须在 DealerBalance 调用后立即在同一线程内捕获
            # 否则主线程读到的可能是其他连接操作的残留错误
            _deposit_last_error = [None]
            def _do_deposit():
                result = api.DealerBalance(request.login, request.amount,
                    int(mt5manager.MTDeal.EnDealAction.DEAL_BALANCE), mt5_comment_tag)
                if result is False:
                    _deposit_last_error[0] = mt5manager.LastError()
                return result
            deal_id = mt5_call_with_timeout(
                _do_deposit,
                timeout=10,
                operation=f"DealerBalance(Deposit, login={request.login})"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("Deposit timeout login=%s: %s", request.login, e)
            return pb.DepositResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="充值超时: MT5 服务器响应慢",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        if deal_id is False:
            raw_last_error = _deposit_last_error[0]
            error_desc = raw_last_error[2] if raw_last_error and len(raw_last_error) >= 3 else ''
            pool_stats = self._pool.stats() if self._pool else {}

            # "Invalid data" 最常见原因：该 MT5 服务器上 login 不存在
            if error_desc == 'Invalid data':
                try:
                    user_check = mt5_call_with_timeout(
                        lambda: api.UserRequest(request.login),
                        timeout=5,
                        operation=f"UserRequest(deposit_diag, login={request.login})"
                    )
                    if user_check is False or user_check is None:
                        logger.error(
                            "Deposit failed: login=%s does NOT exist on this MT5 server. "
                            "raw_last_error=%s pool_total=%s pool_available=%s",
                            request.login, raw_last_error,
                            pool_stats.get('total_connections', '?'),
                            pool_stats.get('available_connections', '?'),
                        )
                        return pb.DepositResponse(
                            ret_code=ERROR_USER_NOT_FOUND,
                            ret_msg=f"充值失败: MT5 账号 {request.login} 不存在",
                            time_now=get_current_timestamp(),
                            result=pb.AccountDetail(login=request.login),
                        )
                except Exception as _diag_err:
                    logger.warning("Deposit diagnostic UserRequest failed: login=%s err=%s", request.login, _diag_err)

            logger.error(
                "Deposit DealerBalance returned False: login=%s amount=%s comment='%s' "
                "raw_last_error=%s pool_total=%s pool_available=%s",
                request.login, request.amount, request.comment,
                raw_last_error,
                pool_stats.get('total_connections', '?'),
                pool_stats.get('available_connections', '?'),
            )
            return pb.DepositResponse(
                ret_code=get_mt5_error_code(raw_last_error),
                ret_msg=f"充值失败: {get_mt5_error_message(raw_last_error)}",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        logger.info("Deposit success login=%s amount=%s deal_id=%s", request.login, request.amount, deal_id)

        # 入金成功后启用交易权限 —— UserRequest(取)→改 Rights→UserUpdate(提交)
        # 复用 user_update 复合操作在 worker 内原地完成（同 UpdateUser 的原因：
        # 取到的 MTUser 绑定着 worker 进程里的连接，不能跨进程改字段再提交）。
        if request.enable_trading:
            try:
                rights = (
                    int(mt5manager.MTUser.EnUsersRights.USER_RIGHT_ENABLED) |
                    int(mt5manager.MTUser.EnUsersRights.USER_RIGHT_PASSWORD) |
                    int(mt5manager.MTUser.EnUsersRights.USER_RIGHT_EXPERT)
                )
                enable_result = mt5_call_with_timeout(
                    lambda: api.user_update(request.login, {"Rights": rights}),
                    timeout=10,
                    operation="UserUpdate(enable_trading)"
                )
                if enable_result is not None and enable_result.ok:
                    logger.info("Deposit: enabled trading rights for login=%s", request.login)
                else:
                    logger.warning("Deposit: enable trading rights returned failure for login=%s", request.login)
            except Exception as e:
                logger.warning("Deposit: failed to enable trading rights: %s", e)

        self._invalidate_user_cache(request.login)
        return pb.DepositResponse(
            ret_code=SUCCESS,
            ret_msg="deposit success",
            time_now=get_current_timestamp(),
            result=pb.AccountDetail(login=request.login),
        )

    @with_pool_connection
    def Withdraw(self, request, context):
        """提现"""
        logger.info("Withdraw request login=%s amount=%s", request.login, request.amount)

        if request.login <= 0 or request.amount <= 0:
            return pb.WithdrawResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="login/amount 参数无效",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        api = self.api

        # 幂等性检查
        if request.comment:
            existing_deal_id = self._check_deal_exists_by_comment(
                api, request.login, request.comment,
                mt5manager.MTDeal.EnDealAction.DEAL_BALANCE, negative=True
            )
            if existing_deal_id == -1:
                return pb.WithdrawResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg="幂等检查超时，请查询交易记录确认状态后再决定是否重试",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )
            if existing_deal_id:
                logger.info("[IDEMPOTENT] Withdraw already executed: login=%s deal_id=%s", request.login, existing_deal_id)
                self._invalidate_user_cache(request.login)
                return pb.WithdrawResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"提现已完成 (幂等响应, deal_id={existing_deal_id})",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )

        try:
            # MT5 deal comment 只保留空格前的 ticket 部分，避免超出 31 字符限制
            mt5_comment_tag = (request.comment or "").split(" ")[0][:31]
            # LastError() 是模块全局状态，必须在 DealerBalance 调用后立即在同一线程内捕获
            _withdraw_last_error = [None]
            def _do_withdraw():
                result = api.DealerBalance(request.login, -request.amount,
                    int(mt5manager.MTDeal.EnDealAction.DEAL_BALANCE), mt5_comment_tag)
                if result is False:
                    _withdraw_last_error[0] = mt5manager.LastError()
                return result
            deal_id = mt5_call_with_timeout(
                _do_withdraw,
                timeout=10,
                operation=f"DealerBalance(Withdraw, login={request.login})"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("Withdraw timeout login=%s: %s", request.login, e)
            return pb.WithdrawResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="提现超时: MT5 服务器响应慢",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        if deal_id is False:
            raw_last_error = _withdraw_last_error[0]
            error_desc = raw_last_error[2] if raw_last_error and len(raw_last_error) >= 3 else ''
            pool_stats = self._pool.stats() if self._pool else {}

            # "Invalid data" 最常见原因：该 MT5 服务器上 login 不存在
            if error_desc == 'Invalid data':
                try:
                    user_check = mt5_call_with_timeout(
                        lambda: api.UserRequest(request.login),
                        timeout=5,
                        operation=f"UserRequest(withdraw_diag, login={request.login})"
                    )
                    if user_check is False or user_check is None:
                        logger.error(
                            "Withdraw failed: login=%s does NOT exist on this MT5 server. "
                            "raw_last_error=%s pool_total=%s pool_available=%s",
                            request.login, raw_last_error,
                            pool_stats.get('total_connections', '?'),
                            pool_stats.get('available_connections', '?'),
                        )
                        return pb.WithdrawResponse(
                            ret_code=ERROR_USER_NOT_FOUND,
                            ret_msg=f"提现失败: MT5 账号 {request.login} 不存在",
                            time_now=get_current_timestamp(),
                            result=pb.AccountDetail(login=request.login),
                        )
                except Exception as _diag_err:
                    logger.warning("Withdraw diagnostic UserRequest failed: login=%s err=%s", request.login, _diag_err)

            logger.error(
                "Withdraw DealerBalance returned False: login=%s amount=%s comment='%s' "
                "raw_last_error=%s pool_total=%s pool_available=%s",
                request.login, request.amount, request.comment,
                raw_last_error,
                pool_stats.get('total_connections', '?'),
                pool_stats.get('available_connections', '?'),
            )
            return pb.WithdrawResponse(
                ret_code=get_mt5_error_code(raw_last_error),
                ret_msg=f"提现失败: {get_mt5_error_message(raw_last_error)}",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        logger.info("Withdraw success login=%s amount=%s deal_id=%s", request.login, request.amount, deal_id)
        self._invalidate_user_cache(request.login)
        return pb.WithdrawResponse(
            ret_code=SUCCESS,
            ret_msg="withdraw success",
            time_now=get_current_timestamp(),
            result=pb.AccountDetail(login=request.login),
        )

    @with_pool_connection
    def CreditDeposit(self, request, context):
        """信用充值"""
        logger.info("CreditDeposit request login=%s amount=%s", request.login, request.amount)

        if request.login <= 0 or request.amount <= 0:
            return pb.CreditDepositResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="login/amount 参数无效",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        api = self.api

        # 幂等性检查
        if request.comment:
            existing_deal_id = self._check_deal_exists_by_comment(
                api, request.login, request.comment,
                mt5manager.MTDeal.EnDealAction.DEAL_CREDIT
            )
            if existing_deal_id == -1:
                return pb.CreditDepositResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg="幂等检查超时，请查询交易记录确认状态后再决定是否重试",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )
            if existing_deal_id:
                logger.info("[IDEMPOTENT] CreditDeposit already executed: login=%s deal_id=%s", request.login, existing_deal_id)
                self._invalidate_user_cache(request.login)
                return pb.CreditDepositResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"信用充值已完成 (幂等响应, deal_id={existing_deal_id})",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )

        try:
            # MT5 deal comment 只保留空格前的 ticket 部分，避免超出 31 字符限制
            mt5_comment_tag = (request.comment or "").split(" ")[0][:31]
            deal_id = mt5_call_with_timeout(
                lambda: api.DealerBalance(request.login, request.amount,
                    int(mt5manager.MTDeal.EnDealAction.DEAL_CREDIT), mt5_comment_tag),
                timeout=10,
                operation=f"DealerBalance(CreditDeposit, login={request.login})"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("CreditDeposit timeout login=%s: %s", request.login, e)
            return pb.CreditDepositResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="信用充值超时: MT5 服务器响应慢",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        if deal_id is False:
            raw_last_error = mt5manager.LastError()
            error = mt5_error()
            logger.error(
                "CreditDeposit DealerBalance returned False: login=%s amount=%s comment='%s' "
                "raw_last_error=%s desc=%s",
                request.login, request.amount, request.comment,
                raw_last_error, get_mt5_error_message(error),
            )
            return pb.CreditDepositResponse(
                ret_code=get_mt5_error_code(error),
                ret_msg=f"信用充值失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        logger.info("CreditDeposit success login=%s amount=%s deal_id=%s", request.login, request.amount, deal_id)
        self._invalidate_user_cache(request.login)
        return pb.CreditDepositResponse(
            ret_code=SUCCESS,
            ret_msg="credit deposit success",
            time_now=get_current_timestamp(),
            result=pb.AccountDetail(login=request.login),
        )

    @with_pool_connection
    def CreditWithdraw(self, request, context):
        """信用提现"""
        logger.info("CreditWithdraw request login=%s amount=%s", request.login, request.amount)

        if request.login <= 0 or request.amount <= 0:
            return pb.CreditWithdrawResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="login/amount 参数无效",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        api = self.api

        # 幂等性检查
        if request.comment:
            existing_deal_id = self._check_deal_exists_by_comment(
                api, request.login, request.comment,
                mt5manager.MTDeal.EnDealAction.DEAL_CREDIT, negative=True
            )
            if existing_deal_id == -1:
                return pb.CreditWithdrawResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg="幂等检查超时，请查询交易记录确认状态后再决定是否重试",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )
            if existing_deal_id:
                logger.info("[IDEMPOTENT] CreditWithdraw already executed: login=%s deal_id=%s", request.login, existing_deal_id)
                self._invalidate_user_cache(request.login)
                return pb.CreditWithdrawResponse(
                    ret_code=SUCCESS,
                    ret_msg=f"信用提现已完成 (幂等响应, deal_id={existing_deal_id})",
                    time_now=get_current_timestamp(),
                    result=pb.AccountDetail(login=request.login),
                )

        try:
            # MT5 deal comment 只保留空格前的 ticket 部分，避免超出 31 字符限制
            mt5_comment_tag = (request.comment or "").split(" ")[0][:31]
            deal_id = mt5_call_with_timeout(
                lambda: api.DealerBalance(request.login, -request.amount,
                    int(mt5manager.MTDeal.EnDealAction.DEAL_CREDIT), mt5_comment_tag),
                timeout=10,
                operation=f"DealerBalance(CreditWithdraw, login={request.login})"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("CreditWithdraw timeout login=%s: %s", request.login, e)
            return pb.CreditWithdrawResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg="信用提现超时: MT5 服务器响应慢",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        if deal_id is False:
            raw_last_error = mt5manager.LastError()
            error = mt5_error()
            logger.error(
                "CreditWithdraw DealerBalance returned False: login=%s amount=%s comment='%s' "
                "raw_last_error=%s desc=%s",
                request.login, request.amount, request.comment,
                raw_last_error, get_mt5_error_message(error),
            )
            return pb.CreditWithdrawResponse(
                ret_code=get_mt5_error_code(error),
                ret_msg=f"信用提现失败: {get_mt5_error_message(error)}",
                time_now=get_current_timestamp(),
                result=pb.AccountDetail(login=request.login),
            )

        logger.info("CreditWithdraw success login=%s amount=%s deal_id=%s", request.login, request.amount, deal_id)
        self._invalidate_user_cache(request.login)
        return pb.CreditWithdrawResponse(
            ret_code=SUCCESS,
            ret_msg="credit withdraw success",
            time_now=get_current_timestamp(),
            result=pb.AccountDetail(login=request.login),
        )
