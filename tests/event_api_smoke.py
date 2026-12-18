"""Check transactional event intake and readback with isolated, generated feed identities."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import secrets
import sys
from threading import Barrier

from http_smoke import Browser, setting


def login(base):
    client = Browser(base)
    client.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))
    return client


def verify(base):
    api = login(base)
    name = "Event lifecycle " + secrets.token_hex(5)
    source = api.request("/admin/sources?mode=live", "POST", dict(name=name, platform="MT5"))["id"]
    endpoint = f"/sources/{source}/events?mode=live"
    snapshot = f"/sources/{source}/snapshot?mode=live"
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=1)

    def time_at(seconds):
        return (start + timedelta(seconds=seconds)).isoformat()

    tick = dict(kind="tick", eventId="q1", symbol="EURUSD", timeUtc=time_at(0), bid=1.01, ask=1.02)
    for invalid in (
        None, {}, [], "invalid", dict(tick, timeUtc={}), dict(tick, timeUtc=None),
        dict(tick, openTimeUtc=[]), dict(tick, currency={}), dict(tick, positionId={}),
        dict(tick, assetLegs=[{}]), dict(tick, exposureRates={"USD": -1}),
        dict(tick, bid=-1), dict(tick, ask="NaN"), dict(tick, ask=1),
        dict(tick, timeUtc="not-an-instant"), dict(tick, timeUtc=time_at(3600)),
        dict(tick, timeUtc="0001-01-01T00:00:00Z"), dict(tick, standardLotDivisor=0),
        dict(tick, tzOffsetMin=100000), dict(tick, tradingDayStartHour=24),
        dict(tick, symbol="a" * 129), dict(tick, kind="balance", login="7", amount="abc"),
    ):
        api.request(endpoint, "POST", [invalid], expected=400)
    api.request(endpoint, "POST", [tick, dict(tick, eventId="q2", kind="other")], expected=400)
    assert api.request(snapshot)["total"] == 0
    assert api.request(endpoint, "POST", [tick])["accepted"] == 1
    assert api.request(endpoint, "POST", [dict(reversed(list(tick.items())))])["duplicates"] == 1
    api.request(endpoint, "POST", [dict(tick, ask=1.04)], expected=409)
    api.request(endpoint, "POST", [dict(tick, eventId="older", timeUtc=time_at(-5))], expected=409)

    account = dict(eventId="a1", kind="account", login="101", group="test", currency="USC",
                   balance=10000, timeUtc=time_at(1))
    opening = dict(kind="open", eventId="o1", timeUtc=time_at(2), side="buy", lots=1.5,
                   login="101", symbol="EURUSD", positionId="750", priceOpen=1.05)
    close = dict(opening, kind="close", eventId="c1", lots=0.5, timeUtc=time_at(3))
    assert api.request(endpoint, "POST", [opening, account, close])["accepted"] == 3
    rows = {r["kind"]: r["data"] for r in api.request(snapshot)["rows"]}
    assert set(rows) == {"tick", "account", "position"}
    assert rows["position"]["lots"] == 1 and rows["position"]["currency"] == "USC"
    assert rows["account"]["balanceUsd"] == 100
    api.request(f"/sources/{source}/snapshot?mode=demo", expected=404)

    # Simultaneous identical deliveries must acknowledge exactly one new observation.
    clients = [login(base) for _ in range(4)]
    barrier = Barrier(len(clients))

    def duplicate(client):
        barrier.wait(timeout=15)
        return client.request(endpoint, "POST", [
            dict(close, eventId="c2", timeUtc=time_at(4), lots=1),
        ])

    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(duplicate, clients))
    assert sum(r["accepted"] for r in replies) == 1
    assert sum(r["duplicates"] for r in replies) == 3
    assert api.request(snapshot)["total"] == 2

    schema = next(s for s in api.request("/rules/schemas?mode=live") if s["type"] == 1)
    rule = dict(type=1, enabled=False, priority="high", name=name, dataSourceId=source,
                params={f["key"]: f["default"] for f in schema["fields"]}, **schema["throttle"])
    for fields in (dict(type={}), dict(type=1.1), dict(dataSourceId=[]),
                   dict(dataSourceId=source + 0.5), dict(name=True), dict(priority={})):
        api.request("/rules?mode=live", "POST", dict(rule, **fields), expected=400)
    created = api.request("/rules?mode=live", "POST", rule)
    target = f"/rules/{created['id']}?mode=live&revision=1"
    api.request(target, "PUT", dict(rule, dataSourceId=103), expected=409)
    api.request(target, "DELETE")
    api.request(f"/admin/sources/{source}?mode=live", "PUT",
                dict(name=name, active=False, revision=1))
    api.request(endpoint, "POST", [dict(tick, eventId="q3", timeUtc=time_at(6))], expected=409)
    print("Passed: metadata validation, watermark and duplicate conflicts, rollback, partial close, concurrent retry and feed isolation")


if __name__ == "__main__":
    verify(sys.argv[1].rstrip("/"))
