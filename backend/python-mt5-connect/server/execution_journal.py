"""Shared write-ahead claims. Never expire or automatically resend unresolved writes."""

import hashlib
import json
import os
import time
from functools import lru_cache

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


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


class ExecutionJournal:
    def __init__(self, client, namespace):
        if not namespace:
            raise ValueError("MT5_JOURNAL_NAMESPACE must identify the MT5 environment and server")
        self.client = client
        self.prefix = "mt5:{" + namespace + "}:"
        self.index = self.prefix + "pending"

    def key(self, *identity):
        return self.prefix + hashlib.sha256(encode(identity).encode()).hexdigest()

    def reserve(self, records):
        pipe = self.client.pipeline(transaction=False)
        for key, payload in records:
            started = time.time()
            record = dict(state="pending", started=started, payload=payload)
            pipe.eval(_CLAIM, 2, key, self.index, encode(record), started)
        return [json.loads(value) if value else None for value in pipe.execute()]

    def resolve(self, records):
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
