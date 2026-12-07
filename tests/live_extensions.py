"""Read back deployed templates and compare the new Live reports with their source ledgers."""

from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def verify(api, mt5, tables, zone):
    templates = api.request("/rules?mode=demo")
    live = api.request("/rules?mode=live")
    matched = {}
    fields = (
        "name",
        "type",
        "priority",
        "scopeGroups",
        "scopeSymbols",
        "scopeLogins",
        "scopeCurrencies",
        "reportIntervalSec",
        "maxRemindCount",
        "resetOnValueChange",
    )
    source = 103
    missing = api.request(f"/rules/source-requirements?mode=live&source={source}")
    by_name = {r["name"]: r for r in live if r["dataSourceId"] == source}
    for t in templates:
        rule = by_name[t["name"]]
        assert all(rule[k] == t[k] for k in fields)
        assert all(rule["params"][k] == v for k, v in t["params"].items())
        assert rule["enabled"] == (t["enabled"] and str(t["type"]) not in missing)
    matched[str(source)] = {
        "matched": len(by_name),
        "enabled": sum(r["enabled"] for r in by_name.values()),
    }

    demo_routing = api.request("/routing-rules?mode=demo")
    live_routing = api.request("/routing-rules?mode=live")
    import json

    assert sorted(
        json.dumps(x["rule"], sort_keys=True) for x in demo_routing
    ) == sorted(json.dumps(x["rule"], sort_keys=True) for x in live_routing)
    eod = {}
    zone_name = str(zone)
    path = "/mt5/eod"
    day = datetime.now(ZoneInfo(zone_name)).date() - timedelta(days=1)
    end = day + timedelta(days=1)
    # Build expected balances independently in Python using integer native units / Decimal.
    from decimal import Decimal

    balances = Counter()
    rows = mt5.read(
        "SELECT Login,Position,Symbol,Action,VolumeExt FROM mt5_positions WHERE Action IN (0,1); "
        + " UNION ALL ".join(
            f"SELECT Login,PositionID,Symbol,1-Action,VolumeExt FROM {tab} WHERE Action IN (0,1) AND PositionID>0 AND TimeMsc>='{end}'"
            for tab in tables
        )
    )
    divisor = Decimal(100000000)
    for login, pos, symbol, side, lots in rows:
        balances[login, pos, symbol] += (
            (1 if side == "0" else -1) * Decimal(lots) / divisor
        )
    expected = {k: v for k, v in balances.items() if v}
    page = 1
    found = {}
    while True:
        result = api.request(f"{path}?mode=live&to={day}&size=200&page={page}")
        for r in result["rows"]:
            assert str(r["tradingDay"]) == str(day)
            found[str(r["login"]), str(r["positionId"]), r["symbol"]] = (
                1 if r["side"] == "buy" else -1
            ) * Decimal(str(r["lots"]))
        if page * 200 >= result["total"]:
            break
        page += 1
    assert expected == found, "MT5 end-of-day ledger differs"
    eod["mt5"] = {
        "day": str(day),
        "matchedPositions": len(found),
        "zone": zone_name,
    }
    return dict(
        markout=sampled_markout(api, mt5, tables, zone),
        templates=matched,
        matchedRoutingRules=len(live_routing),
        eod=eod,
    )


def sampled_markout(api, mt5, tables, zone):
    """Compare the portal's calculation against bid/ask at real MT5 executions."""
    from bisect import bisect_right
    from collections import defaultdict
    from decimal import Decimal

    series = defaultdict(list)
    fills = mt5.read(
        "SELECT * FROM ("
        + " UNION ALL ".join(
            f"SELECT Deal,Login,Symbol,TimeMsc,Action,Price,MarketBid,MarketAsk FROM {t} WHERE Action IN (0,1) AND MarketBid>0 AND MarketAsk>=MarketBid AND VolumeExt>0"
            for t in tables
        )
        + ") inventory ORDER BY TimeMsc DESC,Deal DESC LIMIT 3000"
    )

    def stamp(value):
        return (
            datetime.fromisoformat(value)
            .replace(tzinfo=ZoneInfo(str(zone)))
            .astimezone(timezone.utc)
        )

    for ticket, login, symbol, at, side, price, bid, ask in reversed(fills):
        series[symbol].append(
            (stamp(at), int(ticket), (Decimal(bid) + Decimal(ask)) / 2)
        )
    for ticket, login, symbol, when, side, price, *_ in fills[2:-1]:
        at = stamp(when)
        if at - stamp(fills[-1][3]) < timedelta(seconds=2):
            break
        quotes = series[symbol]
        expected = {}
        for h in (5, 30, 120):
            target = at + timedelta(seconds=h)
            ix = bisect_right(quotes, (target, 10**22, Decimal(0))) - 1
            if ix >= 0 and target - quotes[ix][0] <= timedelta(seconds=1):
                expected[h] = (quotes[ix][2] - Decimal(price)) * (
                    1 if side == "0" else -1
                )
        if expected:
            from urllib.parse import urlencode

            query = urlencode(
                dict(
                    mode="live",
                    login=login,
                    quotes="execution",
                    size=200,
                    **{"from": at.date().isoformat(), "to": at.date().isoformat()},
                )
            )
            endpoint = "/analysis/markout/103?" + query
            page = 1
            while True:
                result = api.request(endpoint + "&page=" + str(page))
                item = next(
                    (r for r in result["rows"] if str(r["ticket"]) == ticket), None
                )
                if item is not None:
                    break
                if page * 200 >= result["total"]:
                    raise AssertionError(
                        "MT5 history has not reached the sampled execution"
                    )
                page += 1
            for h in (5, 30, 120):
                actual = item[f"markout{h}s"]
                if h in expected:
                    assert abs(Decimal(str(actual)) - expected[h]) < Decimal(
                        "0.00000001"
                    )
                else:
                    assert actual is None
            return dict(
                source="MT5 execution-time bid/ask",
                verifiedHorizons=[5, 30, 120],
                coveredHorizons=sorted(expected),
                executionUtc=at.isoformat(),
            )
    raise AssertionError(
        "No execution quote in a markout window in the latest 3000 fills"
    )
