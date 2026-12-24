"""Shared write-ahead claims and MT5 evidence reconciliation. Never auto-resend unresolved writes."""

import hashlib
import json
import logging
import os
import threading
import time
from functools import lru_cache

from mt5_constants import (
    CLOSING_DEAL_ENTRIES,
    DEAL_ENTRY_IN,
    MARKET_ORDER_TYPES,
    MT5_VOLUME_EXT_RATIO,
    MT5_VOLUME_EXT_SCALE,
    MT_RET_OK,
    ORDER_STATE_CANCELED,
)

logger = logging.getLogger(__name__)

_CLAIM = """
local old = redis.call('GET', KEYS[1])
if old then return old end
redis.call('ZADD', KEYS[2], ARGV[2], KEYS[1])
redis.call('SET', KEYS[1], ARGV[1])
return false
"""
_RESOLVE = """
local old = redis.call('GET', KEYS[1])
if not old or cjson.decode(old).state ~= 'pending' then return 0 end
redis.call('SET', KEYS[1], ARGV[1])
redis.call('ZREM', KEYS[2], KEYS[1])
return 1
"""
_CLAIM_BATCH = """
local idx = KEYS[1]
local ts = ARGV[1]
local n = #KEYS - 1
local out = {}
for i = 1, n do
    local k = KEYS[i + 1]
    local old = redis.call('GET', k)
    if old then
        out[i] = old
    else
        redis.call('ZADD', idx, ts, k)
        redis.call('SET', k, ARGV[i + 1])
        out[i] = false
    end
end
return out
"""
_RESOLVE_BATCH = """
local idx = KEYS[1]
local n = #KEYS - 1
local out = {}
for i = 1, n do
    local k = KEYS[i + 1]
    local old = redis.call('GET', k)
    if old and cjson.decode(old).state == 'pending' then
        redis.call('SET', k, ARGV[i])
        redis.call('ZREM', idx, k)
        out[i] = 1
    else
        out[i] = 0
    end
end
return out
"""
_LUA_BATCH_LIMIT = 512


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


class ExecutionJournal:
    def __init__(self, client, namespace):
        if not namespace:
            raise ValueError("MT5_JOURNAL_NAMESPACE must identify the MT5 environment and server")
        self.client = client
        self.prefix = "mt5:{" + namespace + "}:"
        self.index = self.prefix + "pending"
        self._claim_batch = None
        self._resolve_batch = None
        register = getattr(client, "register_script", None)
        if callable(register) and type(client).__module__.startswith("redis"):
            self._claim_batch = register(_CLAIM_BATCH)
            self._resolve_batch = register(_RESOLVE_BATCH)

    def key(self, *identity):
        return self.prefix + hashlib.sha256(encode(identity).encode()).hexdigest()

    def reserve(self, records):
        if not records:
            return []
        if self._claim_batch is not None:
            started = time.time()
            ts = str(started)
            out = []
            for i in range(0, len(records), _LUA_BATCH_LIMIT):
                chunk = records[i : i + _LUA_BATCH_LIMIT]
                keys = [self.index, *(key for key, _ in chunk)]
                args = [
                    ts,
                    *(encode(dict(state="pending", started=started, payload=payload)) for _, payload in chunk),
                ]
                raw = self._claim_batch(keys=keys, args=args)
                out.extend(json.loads(value) if value else None for value in raw)
            return out
        pipe = self.client.pipeline(transaction=False)
        for key, payload in records:
            started = time.time()
            record = dict(state="pending", started=started, payload=payload)
            pipe.eval(_CLAIM, 2, key, self.index, encode(record), started)
        return [json.loads(value) if value else None for value in pipe.execute()]

    def resolve(self, records):
        if not records:
            return []
        if self._resolve_batch is not None:
            finished = time.time()
            out = []
            for i in range(0, len(records), _LUA_BATCH_LIMIT):
                chunk = records[i : i + _LUA_BATCH_LIMIT]
                keys = [self.index, *(key for key, _, _ in chunk)]
                args = [
                    encode(dict(state="resolved", finished=finished, payload=payload, result=result))
                    for _, payload, result in chunk
                ]
                out.extend(self._resolve_batch(keys=keys, args=args))
            return out
        pipe = self.client.pipeline(transaction=False)
        for key, payload, result in records:
            record = dict(state="resolved", finished=time.time(), payload=payload, result=result)
            pipe.eval(_RESOLVE, 2, key, self.index, encode(record))
        return pipe.execute()

    def pending(self, min_age=60, limit=100):
        keys = self.client.zrangebyscore(self.index, 0, time.time() - min_age, start=0, num=limit)
        if not keys:
            return []
        return [
            (key, json.loads(value))
            for key, value in zip(keys, self.client.mget(keys))
            if value and json.loads(value)["state"] == "pending"
        ]


@lru_cache(maxsize=1)
def configured_journal():
    url = os.getenv("MT5_JOURNAL_URL")
    if not url:
        return None
    import redis

    client = redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=3, decode_responses=True)
    return ExecutionJournal(client, os.getenv("MT5_JOURNAL_NAMESPACE"))


def _one(rows):
    return rows[0] if len(rows) == 1 else None


def match_deal(command, deals):
    login = command["login"]
    rows = [d for d in deals if d.Login == login]
    if command["kind"] == "balance":
        found = _one(
            [
                d
                for d in rows
                if d.Action == command["action"] and d.Comment == command["tag"] and d.Profit == command["amount"]
            ]
        )
        if found and found.Deal > 0:
            return dict(deal_ticket=found.Deal)
        return None
    if command["op"] == "ClosePosition":
        from mt5_utils import lots_to_volume

        expected = (
            lots_to_volume(command["volume_lots"], MT5_VOLUME_EXT_SCALE) if command.get("volume_lots") else None
        )
        exits = [
            d
            for d in rows
            if d.PositionID == command["position_ticket"]
            and d.Entry in CLOSING_DEAL_ENTRIES
            and d.Comment == command["reference"]
        ]
        deal = _one(exits)
        if not deal or (expected and deal.VolumeExt != expected):
            return None
    elif command["op"] == "SendOrder":
        fields = command["fields"]
        if fields["Type"] not in MARKET_ORDER_TYPES:
            return None
        deal = _one(
            [
                d
                for d in rows
                if d.Comment == fields["Comment"]
                and d.Action == fields["Type"]
                and d.Symbol == fields["Symbol"]
                and d.Entry == DEAL_ENTRY_IN
                and d.VolumeExt == fields["Volume"] * MT5_VOLUME_EXT_RATIO
            ]
        )
        if not deal:
            return None
    else:
        return None
    return dict(
        code=MT_RET_OK,
        message="Reconciled from deal",
        login=login,
        order_ticket=deal.Order,
        deal_ticket=deal.Deal,
        price=deal.Price,
        profit=deal.Profit,
        volume_ext=deal.VolumeExt,
        profit_confirmed=command["op"] == "ClosePosition",
        close_time=deal.Time,
    )


def reconcile(api, record):
    cmd = record["payload"]
    op = cmd.get("op")
    if op == "CancelOrder":
        order_ticket = cmd["order_ticket"]
        history = api.HistoryRequestByTickets([order_ticket])
        if history and len(history) == 1:
            order = history[0]
            if order.Order == order_ticket and order.Login == cmd["login"] and order.State == ORDER_STATE_CANCELED:
                return dict(code=MT_RET_OK, message="Cancellation verified", order_ticket=order.Order)
        return None
    if op in ("ModifyOrder", "ModifyPosition"):
        return None
    if op == "SendOrder" and cmd["fields"]["Type"] not in MARKET_ORDER_TYPES:
        orders = api.OrderRequestOpen(cmd["login"])
        f = cmd["fields"]
        found = _one(
            [
                o
                for o in (orders or [])
                if o.Login == cmd["login"]
                and o.Comment == f["Comment"]
                and o.Symbol == f["Symbol"]
                and o.Type == f["Type"]
                and o.VolumeInitial == f["Volume"]
                and o.PriceOrder == f["PriceOrder"]
            ]
        )
        if found:
            return dict(code=MT_RET_OK, message="Pending order verified", order_ticket=found.Order)
        return None
    from mt5_utils import get_mt5_tz

    offset = int(get_mt5_tz().utcoffset(None).total_seconds())
    start = int(record["started"]) + offset - 15
    end = min(int(time.time()) + offset + 60, start + 1800)
    deals = api.DealRequest(cmd["login"], start, end)
    return match_deal(cmd, deals) if isinstance(deals, (list, tuple)) else None


class Reconciler:
    def __init__(self, pool, journal):
        self.pool = pool
        self.journal = journal
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="mt5-reconcile", daemon=True)

    def _run(self):
        while not self.stop.wait(10):
            try:
                self.sweep()
            except Exception:
                logger.exception("Reconciliation postponed")

    def sweep(self):
        for key, record in self.journal.pending(min_age=75, limit=20):
            if self.stop.is_set():
                return
            try:
                with self.pool.get_connection(timeout=2) as conn:
                    result = reconcile(conn.api, record)
                if result:
                    self.journal.resolve([(key, record["payload"], result)])
                else:
                    self.journal.client.zadd(self.journal.index, {key: time.time()}, xx=True)
                    logger.warning("No unique execution evidence; request remains unresolved: %s", key)
            except Exception:
                logger.exception("Could not verify execution: %s", key)

    def shutdown(self):
        self.stop.set()
        self.thread.join(timeout=15)
