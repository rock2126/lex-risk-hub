"""Compare API pages, scope identity and full CSV exports to the independent demo inputs."""

import gzip
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from demo_reference import mt5_labels, reference_csv
from http_smoke import Browser, setting

ROOT = Path(__file__).resolve().parents[1]


def records(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(mt5_labels(line))


def check_bundle(api, fixture):
    trades = [
        r["row"]
        for kind, r in records(fixture / "demo.ndjson.gz")
        if kind == "row"
        and r["dataset"] == "hub-report"
        and r["section"] == "positions"
    ]
    sample = next(r for r in trades if r["currency"] == "USD")
    grouped = [
        r
        for r in trades
        if r["currency"] == "USD"
        and r["group"] == sample["group"]
        and r["direction"] == sample["direction"]
        and r["symbol"] == sample["symbol"]
    ]

    def utc(value):
        # The fixture uses .NET timestamps with up to seven fractional digits.
        time = re.sub(r"\.(\d+)Z$", lambda m: "." + m[1][:6].ljust(6, "0") + "Z", value)
        return datetime.fromisoformat(time.replace("Z", "+00:00"))

    def held(r):
        return (utc(r["closeTimeUtc"]) - utc(r["openTimeUtc"])).total_seconds()

    threshold = int(held(sample))
    for op, check in [
        ("lt", lambda v: v < threshold),
        ("ge", lambda v: v >= threshold),
        ("eq", lambda v: int(v) == threshold),
    ]:
        selected = [str(r["ticket"]) for r in grouped if check(held(r))]
        query = urlencode(
            dict(
                groups=sample["group"],
                currency="USD",
                direction=sample["direction"],
                symbol=sample["symbol"],
                holdOp=op,
                holdSecs=threshold,
            )
        )
        url = "/reports/hub-report/positions"
        page = api.request(url + "?" + query + "&size=1")
        export = api.request(url + "/csv?" + query)
        col = export[0].index("ticket")
        assert page["total"] == len(selected), (op, page["total"], len(selected))
        assert [r[col] for r in export[1:]] == selected, op
    api.request(url + "?holdOp=lt", expected=400)
    api.request(url + "?openFrom=2026-02-01&openTo=2026-01-01", expected=400)

    scope_rows = [
        r["row"]
        for r in records(fixture / "demo-scopes.ndjson.gz")
        if r["section"] == "totals-scoped"
    ]
    assert len({r["scopeKey"] for r in scope_rows}) == len(scope_rows)
    options = api.request("/reports/scope-options")
    assert all(set(row) == {"server", "group", "scopeBook"} for row in options)
    assert {(r["server"] or "", r["group"] or "", r["scopeBook"] or "") for r in options} == {
        tuple(json.loads(row["scopeKey"])) for row in scope_rows
    }
    for expected in scope_rows:
        scope = urlencode({"scope": expected["scopeKey"]})
        result = api.request("/reports/hub-risk/totals-scoped?" + scope)
        assert result["total"] == 1 and result["rows"][0] == expected
        hist = api.request("/reports/hub-risk/history-scoped?" + scope)
        assert len({r["date"] for r in hist["rows"]}) == hist["total"]
        assert all(r["scopeKey"] == expected["scopeKey"] for r in hist["rows"])
    books = [(None, 2591), ("a", 200), ("b", 2099), ("hybrid", 292), ("unruled", 0)]
    for book, total in books:
        query = urlencode({"book": book}) if book else ""
        assert (
            api.request("/reports/hub-open/positions?size=1&" + query)["total"] == total
        )
        summary = api.request("/reports/hub-open/positions/metrics?" + query)
        assert summary["trades"] == total
        if book == "a":
            assert (
                round(summary["lots"], 2) == 867.17
                and round(summary["pnlUsd"] / 1000, 2) == 14.11
            )
            grouped_csv = api.request(
                "/reports/hub-open/positions/by-account.csv?" + query
            )
            assert (
                sum(int(r[grouped_csv[0].index("positions")]) for r in grouped_csv[1:])
                == total
            )
    url = "/reports/hub-open/positions"
    sorted_page = api.request(url + "?sort=profitUsd&directionOrder=desc&size=3")
    ordered = api.request(url + "/csv?sort=profitUsd&directionOrder=desc")
    values = [float(row[ordered[0].index("profitUsd")]) for row in ordered[1:]]
    assert values == sorted(values, reverse=True)
    assert values[:3] == [row["profitUsd"] for row in sorted_page["rows"]]
    api.request(url + "?sort=absent", expected=400)
    charts = api.request(url + "/chart?book=a")
    assert (
        charts
        and len(charts) <= 15
        and all(abs(a["value"]) >= abs(b["value"]) for a, b in zip(charts, charts[1:]))
    )
    assert "client-risk" in api.request("/reports/hub-account/details/sections")
    details = list(records(fixture / "demo-details.ndjson.gz"))
    history = next(
        d["data"]
        for d in details
        if d["section"] == "ab-pnl-history" and d["query"] == {}
    )
    usd = [p for p in history if p["coreSymbol"] == "EURUSD"]
    points = api.request("/reports/hub-symrisk/history/books?symbol=EURUSD.m")
    assert [(r["at"], r["aBook"], r["bBook"]) for r in points] == [
        (r["ts"], r["aBook"], r["bBook"]) for r in sorted(usd, key=lambda x: x["ts"])
    ]
    assert not api.request(
        "/reports/hub-symrisk/history/books?book=hybrid&server=MT5-Live-02"
    )
    servers = api.request("/reports/hub-symrisk/history/servers?server=MT5-Live-01")
    assert servers and {p["server"] for p in servers} == {"MT5-Live-01"}
    for dataset in ("hub-open", "hub-report"):
        basepath = "/reports/" + dataset + "/positions"
        totals = api.request(basepath + "/metrics?symbol=EURUSD")
        breakdown = api.request(basepath + "/breakdown?dimension=day&symbol=EURUSD")
        assert sum(r["trades"] for r in breakdown) == totals["trades"]
        assert (
            abs(sum(r["pnlUsd"] for r in breakdown) - totals["pnlUsd"])
            < len(breakdown) * 0.011
        )
    return scope_rows


def run(base):
    api = Browser(base)
    api.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))
    original_schemas = json.loads((ROOT / "reference/live-audit/api.json").read_text())[
        "/api/rule/schemas"
    ]
    # Five original help texts contain platform-specific engine caveats that do not apply to MT5.
    for schema in original_schemas:
        for field in schema["fields"]:
            for key in ("helpEn", "helpZh"):
                value = field.get(key)
                if value and "MT4" in value:
                    value = value.replace(" (always the case on MT4)", "").replace("（MT4 上总是如此）", "")
                    field[key] = re.split(r" NOTE on MT4| On MT4,| An MT4 data source|注意：MT4|MT4 上，|MT4 数据源", value)[0]
    assert api.request("/rules/schemas") == original_schemas
    assert all(
        s["meaningTemplateEn"] and s["meaningTemplateZh"] for s in original_schemas
    )
    print(
        f"Matched {len(original_schemas)} original rule schemas, including both languages and all parameter help"
    )
    account_capture = json.loads((ROOT / "reference/local-contracts.json").read_text())
    account_rows = account_capture["/api/account/page?pageNum=1&pageSize=200"]["rows"]
    for source in {r["dataSourceId"] for r in account_rows if r["dataSourceId"] != 1}:
        original = [r for r in account_rows if r["dataSourceId"] == source]
        current = api.request(f"/reports/trading-accounts?size=200&source={source}")
        assert [r["login"] for r in current["rows"]] == [str(r["login"]) for r in original]
        assert current["alerts"] == sum(r["alertCount"] for r in original)
    account_count = 0
    for path, detail in account_capture.items():
        if not path.startswith("/api/account/") or "recentAlerts" not in detail:
            continue
        account = detail["account"]
        if account["dataSourceId"] == 1:
            continue
        history = api.request(f"/alerts/accounts/{account['dataSourceId']}/{account['login']}")
        assert history["snapshot"] and history["queues"]["pending"] == detail["pendingAlerts"]
        assert [r["id"] for r in history["rows"]] == [r["id"] for r in detail["recentAlerts"]]
        account_count += 1
    assert account_count == 61
    print(f"Matched recent alert IDs, order and pending counts for {account_count} captured accounts")
    fixture = ROOT / "data/risk-fixtures"
    scope_rows = check_bundle(api, fixture)
    clients = json.loads((ROOT / "reference/client-data.json").read_text())["responses"]
    people = {p["idNumber"]: p for response in clients.values() for p in response["groups"]}
    person = next(p for p in people.values() if len(p["accounts"]) > 1)
    lookup = "/reports/hub-account/customers?"
    for account in person["accounts"]:
        query = urlencode({"q": account["login"], "server": mt5_labels(account["server"])})
        matches = api.request(lookup + query)
        assert [m["personId"] for m in matches] == [person["idNumber"]]
    profile = api.request("/reports/hub-account/details/" + str(matches[0]["id"]))
    for key in ("accounts", "summary", "positions"):
        assert profile[key] == json.loads(mt5_labels(json.dumps(person[key])))
    assert api.request(lookup + urlencode({"q": person["idNumber"]}))[0]["personId"] == person["idNumber"]
    for field in ("name", "email"):
        found = []
        page = 1
        while True:
            block = api.request(lookup + urlencode({"q": person[field], "page": page}))
            found.extend(row["personId"] for row in block[:50])
            if len(block) <= 50:
                break
            page += 1
        assert person["idNumber"] in found and len(found) == len(set(found))
    export = api.request("/reports/hub-account/customers/csv?" + query)
    split = export.index(["Open positions"])
    assert [r[2] for r in export[2:split-1]] == [str(a["login"]) for a in person["accounts"]]
    assert len(export[split+2:]) == len(person["positions"]["positions"])
    assert api.request(lookup + urlencode({"q": account["login"], "server": "missing"})) == []
    api.request(lookup + "q=", expected=400)
    api.request(lookup + "q=test&mode=live", expected=404)
    sample = api.request("/reports/hub-account/details?section=client-risk")[0]
    profile = api.request("/reports/hub-account/details/" + str(sample["id"]))
    assert "markout" in profile and "stats" in profile and "routing" in profile
    api.request("/reports/hub-nop/details/" + str(sample["id"]), expected=404)
    api.request("/reports/hub-account/details/sections?mode=live", expected=404)
    categories = api.request("/reports/products/2/categories")
    forex = sum(
        r["symbols"]
        for r in categories
        if r["path"] == "Forex" or r["path"].startswith("Forex" + chr(92))
    )
    assert (
        forex > 0
        and api.request("/reports/products/2?category=Forex")["total"] == forex
    )
    for dataset, filename in (
        ("hub-open", "open-positions.csv"),
        ("hub-report", "closed-positions.csv"),
    ):
        exported = api.request(f"/reports/{dataset}/positions/csv?layout=console")
        with (ROOT / "reference/live-audit" / filename).open(
            encoding="utf-8-sig", newline=""
        ) as capture:
            reader = reference_csv(capture)
            assert next(reader) == exported[0]
            by_ticket = {(row[0], row[5]): row for row in exported[1:]}
            matched = 0
            for original in reader:
                row = by_ticket.get((original[0], original[5]))
                if row is not None:
                    assert row == original, (
                        dataset,
                        [i for i, (a, b) in enumerate(zip(row, original)) if a != b],
                    )
                    matched += 1
            assert matched >= 600
    daily = "/reports/hub-daily/series/csv?" + urlencode(
        {
            "layout": "console",
            "scope": '["","",""]',
            "from": "2026-11-25",
            "to": "2026-12-01",
            "sort": "date",
            "directionOrder": "desc",
        }
    )
    with (ROOT / "reference/live-audit/daily-7d.csv").open(
        encoding="utf-8-sig", newline=""
    ) as capture:
        assert api.request(daily) == list(reference_csv(capture))
    for dataset, section, filename, key, filters in [
        (
            "hub-eodpos",
            "rows",
            "eod-mt5-filtered.csv",
            1,
            {"from": "2026-12-01", "to": "2026-12-01", "server": "MT5-Live-01"},
        ),
        (
            "hub-balance",
            "rows",
            "balance-MT5-deposits-7d.csv",
            3,
            {
                "server": "MT5-Live-01",
                "kind": "deposit",
                "fromAt": "2026-11-25T21:56",
                "toAt": "2026-12-02T21:56",
            },
        ),
        ("hub-clients", "topProfit", "clients-profit.csv", 2, {}),
        ("hub-clients", "topLoss", "clients-loss.csv", 2, {}),
    ]:
        results = api.request(
            f"/reports/{dataset}/{section}/csv?"
            + urlencode(dict(filters, layout="console"))
        )
        with (ROOT / "reference/live-audit" / filename).open(
            encoding="utf-8-sig", newline=""
        ) as capture:
            reader = reference_csv(capture)
            assert results[0] == next(reader), dataset
            matches = {r[key]: r for r in results[1:]}
            count = 0
            for r in reader:
                if r[key] in matches:
                    assert matches[r[key]] == r, (
                        dataset,
                        section,
                        [
                            i
                            for i, (a, b) in enumerate(zip(r, matches[r[key]]))
                            if a != b
                        ],
                    )
                    count += 1
            assert count > 0, dataset

    def golden(name):
        with (ROOT / "reference/live-audit" / name).open(
            encoding="utf-8-sig", newline=""
        ) as file:
            return list(reference_csv(file))

    from decimal import Decimal

    snapshots = json.loads((ROOT / "reference/eod-snapshots.json").read_text())
    days = api.request("/reports/hub-eodpos/snapshot-days")
    source_server = {"mt4": "MT5-Live-02", "mt5": "MT5-Live-01"}
    assert {(d["platform"], d["server"], d["day"]) for d in days} == {
        ("mt5", source_server[a["platform"]], a["date"]) for a in snapshots.values()
    }
    for archive in snapshots.values():
        query = urlencode(
            {
                "from": archive["date"],
                "to": archive["date"],
                "platform": "mt5",
                "server": source_server[archive["platform"]],
            }
        )
        total = api.request("/reports/hub-eodpos/totals?" + query)
        reference = archive["summary"]
        assert (
            total["positions"] == reference["positions"]
            and total["accounts"] == reference["accounts"]
        )
        for actual, expected in (
            (total["lots"], reference["totalLots"]),
            (total["profit"], reference["totalProfit"]),
        ):
            assert abs(Decimal(str(actual)) - Decimal(str(expected))) < Decimal(
                "0.00001"
            )
        series = api.request("/reports/hub-eodpos/rows/chart?" + query)
        expected = reference["bySymbol"][:15]
        assert {r["label"] for r in series} == {r["symbol"] for r in expected}
        by_symbol = {r["label"]: Decimal(str(r["value"])) for r in series}
        assert all(
            abs(by_symbol[r["symbol"]] - Decimal(str(r["profit"]))) < Decimal("0.00001")
            for r in expected
        )
    print(
        f"Matched all four EOD metrics and the top 15 symbols for {len(snapshots)} prototype snapshots"
    )
    cash = api.request(
        "/reports/hub-balance/totals?kind=deposit&server=MT5-Live-01&fromAt=2026-11-25T21:56&toAt=2026-12-02T21:56"
    )
    original = golden("balance-MT5-deposits-7d.csv")
    assert len(cash) == 1 and cash[0]["entries"] == len(original) - 1
    assert (
        abs(float(cash[0]["amountUsd"]) - sum(float(r[8]) for r in original[1:]))
        < 0.001
    )
    for dataset, section, query, board, filename in [
        (
            "hub-recent",
            "recent-pnl",
            {"from": "2026-11-26", "to": "2026-12-02"},
            "profit",
            "recent-last7-boards.csv",
        ),
        ("hub-clients", "client-leaderboard", {}, "profit", "clients-profit.csv"),
        ("hub-clients", "client-leaderboard", {}, "loss", "clients-loss.csv"),
        (
            "hub-clients",
            "client-leaderboard-export",
            {"from": "2026-12-02", "to": "2026-12-02"},
            "all",
            "clients-all.csv",
        ),
    ]:
        choices = api.request("/reports/" + dataset + "/details?section=" + section)
        capture = next(c["id"] for c in choices if c["query"] == query)
        url = (
            "/reports/"
            + dataset
            + "/boards.csv?"
            + urlencode(dict(captureId=capture, board=board))
        )
        expected = golden(filename)
        assert api.request(url) == expected, filename
        assert len(api.request(url + "&search=absentuser")) == 1
        api.request(url + "&mode=live", expected=404)
    assert api.request("/reports/hub-nop/overview.csv") == golden("nop.csv")
    risk_csv = "/reports/hub-risk/exposure.csv"
    with api.http.open(base + "/api" + risk_csv) as download:
        assert (
            download.read()
            == (ROOT / "reference/live-audit/risk-exposure-lp.csv").read_bytes()
        )
    facts = json.loads((ROOT / "reference/serving-facts.json").read_text())["facts"]
    for url, snapshot in facts.items():
        endpoint = urlsplit(mt5_labels(url))
        if endpoint.path != "/api/serving/risk":
            continue
        filters = parse_qs(endpoint.query)
        selection = [filters.get(key, [""])[0] for key in ("server", "groups", "book")]
        query = urlencode({"scope": json.dumps(selection, separators=(",", ":"))})
        detail = api.request("/reports/hub-risk/totals-scoped?" + query)["rows"][0]
        assert detail["servers"] == json.loads(mt5_labels(json.dumps(snapshot["servers"]))), selection
        exposure = api.request("/reports/hub-risk/exposure-scoped?size=200&" + query)
        assert {row["symbol"]: row["tradeVolumeUsd"] for row in exposure["rows"]} == {
            row["symbol"]: row["tradeVolumeUsd"] for row in snapshot["exposure"]
        }, selection
        exported = api.request(risk_csv + "?" + query)
        rows = exported[2 : exported.index([])]
        expected_rows = snapshot["exposure"]
        assert [row[0] for row in rows] == [row["symbol"] for row in expected_rows]
        assert [float(row[3]) for row in rows] == [
            row["netVolume"] for row in expected_rows
        ]
    api.request(risk_csv + "?scope=missing", expected=404)
    api.request(risk_csv + "?mode=live", expected=404)
    dashboard = api.request("/dashboard")
    assert sum(r["total"] for r in dashboard["distribution"]) == sum(
        r["total"] for r in dashboard["queues"]
    )
    assert len(dashboard["latest"]) <= 10
    day = dashboard["trend"][0]
    scoped = api.request(f"/dashboard?from={day['day']}&to={day['day']}")
    assert scoped["trend"] == [day]
    assert sum(row["total"] for row in scoped["distribution"]) == day["total"]
    assert scoped["activity"] == dashboard["activity"]
    api.request("/dashboard?from=2026-12-02&to=2026-12-01", expected=400)
    print(
        f"Passed: closed trade holding time and compound filters, ordered CSV, {len(scope_rows)} unique scopes and histories, dashboard counts, four book totals, sorting, chart, product tree and account Markout"
    )


if __name__ == "__main__":
    base = sys.argv[1].rstrip("/")
    if "--portable" in sys.argv[2:]:
        browser = Browser(base)
        browser.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))
        scopes = check_bundle(browser, ROOT / "fixtures/bundle")
        assert scopes
        print(f"Passed: distributed positions, holding times, CSV sorting, all book totals, {len(scopes)} scopes and history")
    else:
        run(base)
