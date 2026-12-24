"""Balance and credit operations share one write path across both transports."""

import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock

import MT5Manager as mt5manager
import pb2 as pb
from cache import CacheKeys
from connection_pool import MT5ConnectionPool
from execution_journal import configured_journal
from mt5_constants import MT5_COMMENT_MAX_UTF16_BYTES
from mt5_utils import (
    ERROR_GENERIC,
    ERROR_INVALID_PARAM,
    ERROR_TIMEOUT,
    ERROR_USER_NOT_FOUND,
    SUCCESS,
    get_current_timestamp,
    get_mt5_error_code,
    get_mt5_error_message,
    get_mt5_tz,
)
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService

logger = logging.getLogger(__name__)
HISTORY_SECONDS = 600
CLOCK_SKEW_SECONDS = 60


def idempotency_window(now_epoch: float) -> tuple[int, int]:
    now = int(now_epoch) + int(get_mt5_tz().utcoffset(None).total_seconds())
    return now - HISTORY_SECONDS, now + CLOCK_SKEW_SECONDS


@dataclass(frozen=True, slots=True)
class BalanceOperation:
    credit: bool
    negative: bool

    @property
    def action(self):
        actions = mt5manager.MTDeal.EnDealAction
        return int(actions.DEAL_CREDIT if self.credit else actions.DEAL_BALANCE)

    def reply(self, login: int, code: int, message: str, deal_ticket: int = 0):
        return pb.BalanceOperationResponse(
            ret_code=code,
            ret_msg=message,
            time_now=get_current_timestamp(),
            result=pb.BalanceOperationResponse.Result(login=login, deal_ticket=deal_ticket),
        )


DEPOSIT = BalanceOperation(False, False)
WITHDRAW = BalanceOperation(False, True)
CREDIT_DEPOSIT = BalanceOperation(True, False)
CREDIT_WITHDRAW = BalanceOperation(True, True)


@dataclass(frozen=True, slots=True)
class Receipt:
    amount: float
    deal_ticket: int | None
    expires: float


class ReferenceConflict(ValueError):
    pass


def reference_tag(comment: str) -> str:
    # MT5 历史中的业务键沿用首个空格之前的标识，说明文字不参与查重。
    tag = comment.partition(" ")[0]
    if comment and (not tag.strip() or "\x00" in tag or len(tag.encode("utf-16-le")) > MT5_COMMENT_MAX_UTF16_BYTES):
        raise ValueError("资金备注首段需为 1–31 个 UTF-16 单元的唯一标识")
    return tag


class BalanceService(BaseService, rpc.MT5ManagerServicer):
    METHODS = ["Deposit", "Withdraw", "CreditDeposit", "CreditWithdraw"]

    def __init__(self, pool: MT5ConnectionPool, cache=None):
        super().__init__(pool)
        self._cache = cache
        self._journal = configured_journal()
        self._locks = [Lock() for _ in range(128)]
        self._receipts = [{} for _ in self._locks]

    def Deposit(self, request, context):
        return self._execute(DEPOSIT, request)

    def Withdraw(self, request, context):
        return self._execute(WITHDRAW, request)

    def CreditDeposit(self, request, context):
        return self._execute(CREDIT_DEPOSIT, request)

    def CreditWithdraw(self, request, context):
        return self._execute(CREDIT_WITHDRAW, request)

    def _execute(self, op: BalanceOperation, request):
        login, amount = request.login, request.amount
        if login <= 0 or not math.isfinite(amount) or not 0 < amount <= 1_000_000_000:
            return op.reply(login, ERROR_INVALID_PARAM, "login/amount 参数无效")
        try:
            tag = reference_tag(request.comment)
        except ValueError as exc:
            return op.reply(login, ERROR_INVALID_PARAM, str(exc))

        if self._journal and not tag:
            return op.reply(login, ERROR_INVALID_PARAM, "资金操作需要唯一的业务备注")
        index = login % len(self._locks)
        key = (login, op.credit, op.negative, tag)
        lock = self._locks[index]
        if not lock.acquire(timeout=10):
            return op.reply(login, ERROR_TIMEOUT, "账户操作排队超时，未提交资金请求")
        try:
            receipts = self._receipts[index]
            now = time.monotonic()
            for expired in [k for k, v in receipts.items() if v.expires <= now]:
                del receipts[expired]
            previous = receipts.get(key) if tag else None
            if previous and previous.amount != amount:
                raise ReferenceConflict("业务键已用于不同金额")
            if previous and previous.deal_ticket:
                return self._duplicate(op, login, previous.deal_ticket)

            with self._pool.get_connection() as conn:
                if tag:
                    match = self._check_deal_exists_by_comment(
                        conn.api, login, tag, op.action, negative=op.negative, amount=amount
                    )
                    if match:
                        return self._duplicate(op, login, match)
                    if previous:
                        return op.reply(login, ERROR_TIMEOUT, "前次资金结果未知，未重复提交，请核对 MT5 流水")
                return self._write(conn, op, request, tag, receipts, key)
        except ReferenceConflict as exc:
            return op.reply(login, ERROR_INVALID_PARAM, str(exc))
        except Exception as exc:
            logger.exception("Balance lookup or connection failed for login=%s", login)
            return op.reply(
                login,
                ERROR_TIMEOUT if isinstance(exc, TimeoutError) else ERROR_GENERIC,
                "资金查重或连接失败，未提交新请求",
            )
        finally:
            lock.release()

    @staticmethod
    def _duplicate(op: BalanceOperation, login: int, deal_ticket: int):
        return op.reply(login, SUCCESS, f"该资金操作已完成，deal_ticket={deal_ticket}", deal_ticket=deal_ticket)

    @staticmethod
    def _check_deal_exists_by_comment(api, login, comment, deal_action, negative=False, amount=None):
        if not comment:
            return None
        deals = api.DealRequest(login, *idempotency_window(time.time()))
        if not isinstance(deals, (list, tuple)):
            if deals is False and get_mt5_error_code(mt5manager.LastError()) == ERROR_USER_NOT_FOUND:
                return None
            raise RuntimeError("DealRequest did not return history")
        for deal in deals:
            if deal.Comment != comment or deal.Action != deal_action:
                continue
            profit = float(deal.Profit)
            if profit == 0 or (profit < 0) != negative:
                continue
            if amount is not None and abs(profit) != amount:
                raise ReferenceConflict("同一业务键的历史金额不一致")
            if int(deal.Deal) <= 0:
                raise RuntimeError("Missing balance deal ticket")
            return int(deal.Deal)
        return None

    def _write(self, conn, op: BalanceOperation, request, tag, receipts, key):
        login, amount = request.login, request.amount
        value = -amount if op.negative else amount
        if self._journal:
            record_key = self._journal.key("balance", *key)
            payload = dict(kind="balance", login=login, action=op.action, amount=value, tag=tag)
            existing = self._journal.reserve([(record_key, payload)])[0]
            if existing:
                if existing["payload"] != payload:
                    raise ReferenceConflict("业务键已用于不同金额")
                if existing["state"] == "pending":
                    return op.reply(login, ERROR_TIMEOUT, "资金操作处理中或待对账，未重复提交")
                return self._duplicate(op, login, existing["result"]["deal_ticket"])
        if tag:
            receipts[key] = Receipt(amount, None, time.monotonic() + HISTORY_SECONDS)
        try:
            deal_ticket = conn.api.DealerBalance(login, value, op.action, tag)
            if deal_ticket is False:
                err = mt5manager.LastError()
                code = get_mt5_error_code(err) or ERROR_GENERIC
                return op.reply(login, code, f"资金操作未确认，请核对流水。{get_mt5_error_message(err)}")
            if type(deal_ticket) is not int or deal_ticket <= 0:
                raise RuntimeError("Missing DealerBalance deal ticket")
        except Exception:
            logger.exception("Unknown DealerBalance outcome for login=%s", login)
            return op.reply(login, ERROR_TIMEOUT, "资金执行结果未知，请核对 MT5 流水，勿直接重试")
        finally:
            self._invalidate_user_cache(login)

        if tag:
            receipts[key] = Receipt(amount, deal_ticket, time.monotonic() + HISTORY_SECONDS)
        if self._journal:
            try:
                self._journal.resolve([(record_key, payload, {"deal_ticket": deal_ticket})])
            except Exception:
                logger.exception("Deal %s executed, durable confirmation pending", deal_ticket)
        message = f"资金操作成功，deal_ticket={deal_ticket}"
        if op is DEPOSIT and getattr(request, "enable_trading", False):
            try:
                if not conn.api.enable_trading(login):
                    raise RuntimeError("UserUpdate failed")
            except Exception:
                logger.exception("Trading enablement failed after deal=%s", deal_ticket)
                message += "，交易权限未确认，请单独核对权限，勿重复入金"
        return op.reply(login, SUCCESS, message, deal_ticket=deal_ticket)

    def _invalidate_user_cache(self, login: int):
        if not self._cache or not self._cache.enabled:
            return
        try:
            today = datetime.now(timezone.utc).strftime("%Y%m%d")
            self._cache.delete_many(
                [
                    CacheKeys.user(login),
                    CacheKeys.account(login),
                    CacheKeys.open_orders(login),
                    CacheKeys.positions(login),
                    CacheKeys.deals_daily(login, today),
                    CacheKeys.history_orders_daily(login, today),
                ]
            )
        except Exception:
            logger.exception("Cache invalidation failed for login=%s", login)
