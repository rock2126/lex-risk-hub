"""ST Demo only. 500 independent HTTP connections, stage barriers and SDK readback."""

import argparse
import asyncio
from collections import Counter
import json
import math
import os
import pathlib
import secrets
import time


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def probe(kind, n):
    return query(kind, list(range(base, base + n)))


def rows(method, *args):
    data = getattr(a, method)(*args)
    if isinstance(data, (list, tuple)):
        return data
    if int(m.LastError()[1]) == 13:
        return []
    raise ValueError(method + str(m.LastError()))


def query(op, logins):
    if op == "check":
        users = rows("UserRequestByLogins", logins)
        assert len(users) == len(logins) and all(
            u.Group == group and u.FirstName == u.Comment == marker + str(u.Login) for u in users
        )
        return {u.Login: [u.Balance, u.Equity, u.Credit] for u in rows("UserAccountRequestByLogins", logins)}
    if op == "pos":
        return [
            [p.Login, p.Position, p.Symbol, p.VolumeExt, p.PriceSL, p.PriceTP, p.Comment, p.Action]
            for p in rows("PositionRequestByLogins", logins)
        ]
    if op == "ord":
        return [
            [p.Login, p.Order, p.Symbol, p.VolumeCurrentExt, p.PriceOrder, p.Type, p.Comment]
            for p in rows("OrderRequestByLogins", logins)
        ]
    if op == "deals":
        return [
            [
                x.Login,
                x.Deal,
                x.Order,
                x.PositionID,
                x.Action,
                x.Entry,
                x.VolumeExt,
                x.Profit,
                x.Commission,
                x.Storage,
                x.Fee,
                x.Comment,
            ]
            for x in rows("DealRequestByLogins", logins, int(time.time()) + offset - 10800, int(time.time()) + offset + 60)
        ]
    if op == "history":
        return [
            [x.Login, x.Order, x.State, x.VolumeInitialExt, x.PriceOrder, x.Comment]
            for x in rows(
                "HistoryRequestByLogins", logins, int(time.time()) + offset - 10800, int(time.time()) + offset + 60
            )
        ]
    raise ValueError(op)


class Conn:
    def __init__(self):
        self.writer = None

    async def setup(self):
        if self.writer:
            self.writer.close()
        self.reader, self.writer = await asyncio.wait_for(asyncio.open_connection(host, port), 10)

    async def req(self, verb, url, data=None, key=""):
        raw = json.dumps(data, separators=(",", ":")).encode() if data is not None else b""
        return (
            f"{verb} {url} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: keep-alive\r\nX-Internal-Token: "
            + os.environ["AUTH_INTERNAL_TOKEN"]
            + "\r\nContent-Type: application/json\r\nContent-Length: "
            + str(len(raw))
            + "\r\n"
            + ("Idempotency-Key: " + key + "\r\n" if key else "")
            + "\r\n"
        ).encode() + raw

    async def send(self, msg):
        self.writer.write(msg)
        await self.writer.drain()
        hdr = (await self.reader.readuntil(b"\r\n\r\n")).decode().split("\r\n")
        status = int(hdr[0].split()[1])
        headers = {k.lower(): v.strip() for k, v in (x.split(":", 1) for x in hdr[1:] if ":" in x)}
        data = await self.reader.readexactly(int(headers["content-length"]))
        parsed = json.loads(data)
        if "x-mt5-dealer-ms" in headers and isinstance(parsed, dict):
            parsed["dealer_ms"] = float(headers["x-mt5-dealer-ms"])
        return status, parsed

    async def warm(self):
        for attempt in range(3):
            try:
                if not self.writer or self.reader.at_eof():
                    await self.setup()
                status, d = await asyncio.wait_for(self.send(await self.req("GET", "/health")), 8)
                assert status == 200 and d["service"] == "python-mt5-connect"
                return
            except Exception:
                if attempt == 2:
                    raise
                if self.writer:
                    self.writer.close()
                self.writer = None


async def bench(n, name):
    assert 1 <= n <= 500
    ls = list(range(base, base + n))
    conns = [Conn() for _ in ls]
    known = set()
    tag = "LT" + secrets.token_hex(4)
    out = D / (name + ".jsonl")
    assert not out.exists()

    def log(d):
        with out.open("a") as f:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    def state(k):
        items = probe(k, n)
        assert all(x[0] in ls and x[2] == "EURUSD" and x[3] == 1000000 for x in items), "unexpected inventory"
        assert len({x[0] for x in items}) == len(items)
        return {x[0]: x for x in items}

    def verify(k, want, check=lambda r: True):
        for _ in range(3):
            rows = state(k)
            if len(rows) == want and all(check(v) for v in rows.values()):
                return rows
            time.sleep(0.3)
        raise AssertionError((k, want, len(rows)))

    await conns[0].warm()
    status, info = await conns[0].send(await conns[0].req("GET", "/api/v1/monitoring/server-info"))
    assert info["result"] == {"server_name": server, "server_address": address}
    a = probe("check", n)
    assert len(a) == n and all(40 < v[0] <= 101 and v[2] == 0 for v in a.values())
    assert not state("pos") and not state("ord")
    status, tick = await conns[0].send(await conns[0].req("GET", "/api/v1/quotes/latest?symbol=EURUSD"))
    print("quote shape", list(tick.keys()), flush=True)
    q = tick.get("result") or tick.get("quote") or tick
    px = float(q["bid"])
    assert 0.5 < px < 2
    price = round(px * 0.94, 5)
    update = round(price - 0.001, 5)
    sl = round(px * 0.92, 5)
    print(name, "preflight", n, price, tag, flush=True)

    async def warm():
        for i in range(0, n, 40):
            await asyncio.gather(*(c.warm() for c in conns[i : i + 40]))

    async def stage(op, build, k, want, valid):
        msgs = [await c.req(*build(login), key=f"{tag}{op[:3]}{login}") for login, c in zip(ls, conns)]
        await warm()
        gate = asyncio.Event()
        clock = time.perf_counter_ns

        async def one(c, msg, login):
            await gate.wait()
            s = clock()
            try:
                status, d = await asyncio.wait_for(c.send(msg), 65)
            except Exception as e:
                status, d = -1, {"ret_code": -1, "ret_msg": type(e).__name__}
            e = clock()
            return dict(
                op=op,
                login=login,
                start=s,
                end=e,
                ms=(e - s) / 1e6,
                http=status,
                code=d.get("ret_code", -1),
                order=int(d.get("order_ticket") or 0),
                deal=d.get("deal_ticket"),
                confirmed=d.get("profit_confirmed"),
                dealer=d.get("dealer_ms"),
                profit=d.get("profit"),
                msg=str(d.get("ret_msg", ""))[:150],
            )

        jobs = [asyncio.create_task(one(c, m, login)) for c, m, login in zip(conns, msgs, ls)]
        await asyncio.sleep(0)
        started = clock()
        gate.set()
        results = await asyncio.gather(*jobs)
        for r in results:
            log(r)
        success = [r for r in results if (r["http"], r["code"]) == (200, 0)]
        print(
            op,
            len(success),
            "of",
            n,
            "p95",
            round(sorted(r["ms"] for r in results)[math.ceil(0.95 * n) - 1], 2),
            "spread",
            round((max(r["start"] for r in results) - started) / 1e6, 2),
            "errors",
            Counter((r["code"], r["msg"][:55]) for r in results if r not in success).most_common(3),
            flush=True,
        )
        rows = verify(k, want, valid)
        known.update(v[1] for v in rows.values() if v[6].startswith(tag))
        if op == "pending":
            assert all(r["order"] == rows[r["login"]][1] for r in results)
        assert len(success) == n
        log(dict(verified=op, count=len(rows), start=started, end=clock(), items=list(rows.values())))
        return rows

    prefix = "/api/v1/trade/"

    def order(login, kind):
        return (
            "POST",
            prefix + "orders",
            dict(
                login=login,
                symbol="EURUSD",
                order_type=kind,
                price_order=0 if kind == "buy" else price,
                volume_lots=0.01,
                comment=tag + ("ope" if kind == "buy" else "pen") + str(login),
            ),
        )

    begin = time.perf_counter_ns()
    try:
        orders = await stage(
            "pending",
            lambda login: order(login, "buy_limit"),
            "ord",
            n,
            lambda v: abs(v[4] - price) < 0.000001 and v[6].startswith(tag),
        )
        await stage(
            "amend",
            lambda login: ("PATCH", prefix + "orders/" + str(orders[login][1]), dict(login=login, price_order=update)),
            "ord",
            n,
            lambda v: abs(v[4] - update) < 0.000001,
        )
        await stage(
            "cancel",
            lambda login: ("DELETE", prefix + "orders/" + str(orders[login][1]) + "?login=" + str(login)),
            "ord",
            0,
            lambda v: True,
        )
        pos = await stage("open", lambda login: order(login, "buy"), "pos", n, lambda v: v[6].startswith(tag))
        await stage(
            "protect",
            lambda login: ("PATCH", prefix + "positions/" + str(pos[login][1]), dict(login=login, price_sl=sl)),
            "pos",
            n,
            lambda v: abs(v[4] - sl) < 0.000001,
        )
        await stage(
            "close",
            lambda login: ("POST", prefix + "positions/" + str(pos[login][1]) + "/close", dict(login=login, volume_lots=0.01)),
            "pos",
            0,
            lambda v: True,
        )
        log(dict(finished=True, start=begin, end=time.perf_counter_ns(), tag=tag))
    finally:
        for c in conns:
            if c.writer:
                c.writer.close()
        for kind in ("ord", "pos"):
            rows = state(kind)
            if rows:
                await asyncio.sleep(2)
                rows = state(kind)
                print("cleanup", kind, len(rows), flush=True)
                c = Conn()
                for login, v in rows.items():
                    assert v[6].startswith(tag) or v[1] in known
                    await c.warm()
                    req = (
                        ("DELETE", prefix + "orders/" + str(v[1]) + "?login=" + str(login))
                        if kind == "ord"
                        else ("POST", prefix + "positions/" + str(v[1]) + "/close", dict(login=login, volume_lots=0.01))
                    )
                    response = await asyncio.wait_for(c.send(await c.req(*req)), 30)
                    log(dict(cleanup=kind, login=login, code=response[1].get("ret_code")))
                c.writer.close()
            verify(kind, 0)
        print("flat", n, flush=True)


def pct(samples):
    data = sorted(samples)
    return [round(data[math.ceil(q * len(data)) - 1], 2) for q in (0.5, 0.95, 0.99, 1)] if data else []


def summary(name):
    lines = [json.loads(login) for login in (D / (name + ".jsonl")).read_text().splitlines()]
    rows = [r for r in lines if "op" in r]
    valid = [r for r in rows if r["http"] == 200 and r["code"] == 0]
    checks = {r["verified"]: r for r in lines if "verified" in r}
    span = (
        sum(
            (max(r["end"] for r in rows if r["op"] == op) - min(r["start"] for r in rows if r["op"] == op))
            for op in set(r["op"] for r in rows)
        )
        / 1e9
    )
    peak = i = 0
    ends = sorted(r["end"] for r in valid)
    for j, t in enumerate(ends):
        while ends[i] <= t - 10**9:
            i += 1
        peak = max(peak, j - i + 1)
    elapsed = (lines[-1]["end"] - lines[-1]["start"]) / 1e9 if lines[-1].get("finished") else None
    res = dict(name=name, ok=len(valid), n=len(rows), peak=peak, complete_s=elapsed, batch_s=span, ops={})
    for op in dict.fromkeys(r["op"] for r in rows):
        allr = [r for r in rows if r["op"] == op]
        good = [r for r in valid if r["op"] == op]
        x = min(r["start"] for r in allr)
        duration = (max(r["end"] for r in allr) - x) / 1e9
        events = sorted([(r["start"], 1) for r in allr] + [(r["end"], -1) for r in allr])
        active = maximum = 0
        for _, v in events:
            active += v
            maximum = max(maximum, active)
        row = dict(
            n=len(allr),
            ok=len(good),
            fail=len(allr) - len(good),
            inflight=maximum,
            send_ms=round((max(r["start"] for r in allr) - x) / 1e6, 2),
            p=pct([r["ms"] for r in good]),
            dealer=pct([r.get("dealer") for r in good if r.get("dealer") is not None]),
            verified=pct([(checks[op]["end"] - r["start"]) / 1e6 for r in good]) if op in checks else [],
            sec=duration,
            rate=round(len(good) / duration, 2),
        )
        res["ops"][op] = row
    return res


def audit(n, name):
    results = [json.loads(x) for x in (D / (name + ".jsonl")).read_text().splitlines()]
    ticks = probe("deals", n)
    history = probe("history", n)
    byorder = {i[2]: i for i in ticks if i[4] in (0, 1)}
    orders = {o[1]: o for o in history}
    positions = {r["verified"]: {x[0]: x for x in r["items"]} for r in results if "verified" in r}
    (D / (name + ".deals")).write_text(json.dumps(ticks))
    (D / (name + ".orders")).write_text(json.dumps(history))
    errors = []
    for r in results:
        if r.get("op") not in ("open", "close", "pending"):
            continue
        login = r["login"]
        ticket = r["order"]
        k = r["op"]
        if k == "pending":
            if ticket not in orders or orders[ticket][0] != login or int(orders[ticket][2]) != 2:
                errors.append((login, ticket, "pending"))
        else:
            d = byorder.get(ticket)
            if (
                not d
                or d[0] != login
                or d[6] != 1000000
                or d[3] != positions["open"][login][1]
                or d[4:6] != ([0, 0] if k == "open" else [1, 1])
            ):
                errors.append((login, ticket, k))
            elif r.get("deal") != d[1] or k == "close" and (not r["confirmed"] or abs(d[7] - r["profit"]) > 1e-7):
                errors.append((login, ticket, "profit or deal id"))
    print(
        name,
        "inventory",
        len(probe("pos", n)),
        len(probe("ord", n)),
        "audit",
        n * 3 - len(errors),
        "of",
        n * 3,
        errors[:5],
    )
    assert not errors


def main():
    global base, host, port, address, server, marker, group, D, a, m, offset
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-login", type=int, required=True)
    parser.add_argument("--count", type=int, choices=range(1, 501), metavar="1..500", required=True)
    parser.add_argument("--marker", required=True, help="Expected FirstName and Comment prefix, followed by the login")
    parser.add_argument("--group", required=True)
    parser.add_argument("--st-server", required=True)
    parser.add_argument("--st-address", required=True)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    parser.add_argument("--execute-demo", action="store_true")
    args = parser.parse_args()
    require(__debug__, "Optimized Python is not supported, run without -O")
    require(args.execute_demo and args.marker and args.group.lower().startswith("demo" + chr(92)), "Demo only")
    base, marker, group = args.first_login, args.marker, args.group
    server, address = args.st_server, args.st_address
    require(server == "LexMarkets-Trade" and address == os.environ["MT5_ACCESS_SERVER"], "Wrong ST endpoint")
    require(os.environ.get("AUTH_INTERNAL_TOKEN"), "Missing internal token")
    host, port = "127.0.0.1", int(os.getenv("HTTP_PORT", "18183"))
    D = args.output.resolve()
    D.mkdir(mode=0o700, parents=True, exist_ok=False)
    import MT5Manager as sdk

    m = sdk
    a = m.ManagerAPI()
    require(
        a.Connect(address, int(os.environ["MANAGER_LOGIN"]), os.environ["MANAGER_PASSWORD"], 0, 30000),
        "SDK connection failed",
    )
    try:
        require(a.NetworkServer() == server, "Unexpected MT5 server")
        offset = round((int(a.TimeServerRequest()) / 1000 - time.time()) / 3600) * 3600
        require(abs(offset) <= 14 * 3600, "Invalid server clock")
        asyncio.run(bench(args.count, "run"))
        audit(args.count, "run")
        result = summary("run")
        (D / "metrics.json").write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
        return (
            0
            if all(
                r["p"][1] <= 200 and r["p"][2] <= 200 and r["inflight"] == args.count for r in result["ops"].values()
            )
            else 2
        )
    finally:
        a.Disconnect()


if __name__ == "__main__":
    raise SystemExit(main())
