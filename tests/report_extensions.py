"""Verify Demo aggregations, linked report filters and full exports on a disposable stack."""

import sys
from urllib.parse import urlencode

from http_smoke import Browser, setting


def check_demo_extensions(api):
    assert isinstance(api.request("/alerts/risk-exceptions?mode=live"), list)
    snapshot = api.request("/sources/103/snapshot?mode=live&size=1")
    assert isinstance(snapshot["total"], int) and len(snapshot["rows"]) <= 1
    for book, dataset in (("open", "hub-open"), ("closed", "hub-report")):
        endpoint = "/analysis/trades?book=" + book
        options = api.request("/analysis/trades/options?book=" + book)
        assert options["server"] and options["symbol"] and options["group"]
        positions = api.request(f"/reports/{dataset}/positions?size=1")
        if book == "closed":
            ordered = "/reports/hub-report/positions?sort=closeTimeUtc&directionOrder=desc"
            whole = api.request(ordered + "&size=1100")
            deep = api.request(ordered + "&size=50&page=21")
            assert deep["total"] == whole["total"] == positions["total"]
            assert deep["rows"] == whole["rows"][1000:1050]
            missing = api.request(ordered + "&symbol=__NO_SUCH_SYMBOL__&size=50&page=21")
            assert not missing["rows"] and missing["total"] == 0
            assert api.request(ordered + "&size=1")["total"] == positions["total"]
        totals = None
        for dimension in ("symbol", "day", "country", "server", "account", "group"):
            result = api.request(endpoint + "&dimension=" + dimension)
            assert 0 < len(result["rows"]) == min(100, result["total"]), dimension
            assert result["totals"]["trades"] == positions["total"]
            if totals is None:
                totals = result["totals"]
                assert abs(totals["lots"] - totals["buyLots"] - totals["sellLots"]) < 0.0002
                fees = sum(totals[k] for k in ("commissionUsd", "swapUsd", "feeUsd"))
                assert abs(totals["grossUsd"] + fees - totals["netUsd"]) < 0.03
                metrics = api.request(f"/reports/{dataset}/positions/metrics")
                assert metrics["pnlUsd"] == totals["grossUsd" if book == "open" else "netUsd"]
                first = result["rows"][0]
                subset = api.request(endpoint + "&" + urlencode({"symbol": first["bucket"]}))
                assert subset["total"] == 1
                assert subset["totals"] == {k: first[k] for k in totals}
            assert totals == result["totals"], dimension
            if result["total"] <= 100:
                assert sum(row["trades"] for row in result["rows"]) == positions["total"]
            else:
                page2 = api.request(endpoint + "&dimension=" + dimension + "&page=2")
                assert page2["totals"] == totals
                assert {r["bucket"] for r in page2["rows"]}.isdisjoint(
                    r["bucket"] for r in result["rows"]
                )
        api.request(endpoint + "&from=2026-01-02&to=2026-01-01", expected=400)
        api.request(endpoint + "&dimension=unknown", expected=400)
        api.request(endpoint + "&mode=live", expected=404)

    scope = "?" + urlencode(dict(scope='["","",""]'))
    dates = "from=2026-11-25&to=2026-12-01"
    rows = api.request("/reports/hub-clients/periods/rows?" + dates)
    assert rows and all(row["server"] and row["login"] for row in rows)
    for dimension in ("books", "servers"):
        series = api.request("/reports/hub-symrisk/history/" + dimension)
        assert series and all(row["at"] for row in series)
    assert api.request("/reports/products/2/categories")
    assert "recent-pnl" in api.request("/reports/hub-recent/details/sections")
    boards = api.request("/reports/hub-recent/details?section=recent-pnl")
    dated = next(b for b in boards if b["query"].get("from") and b["query"].get("to"))
    for path in (
        "hub-account/customers/csv?q=100001",
        "hub-country/selection.csv",
        "hub-currency/exposure.csv" + scope,
        "hub-daily/series/csv" + scope + "&" + dates,
        "hub-nop/overview.csv",
        "hub-risk/exposure.csv",
        "hub-open/positions/by-account.csv",
        "hub-recent/boards.csv?captureId=" + str(dated["id"]),
    ):
        exported = api.request("/reports/" + path)
        assert isinstance(exported, list) and len(exported) > 1 and exported[0], path
    print("Passed: both trade books, six dimensions, filtered totals, pagination, history and eight specialized CSV exports")


if __name__ == "__main__":
    browser = Browser(sys.argv[1].rstrip("/"))
    browser.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))
    check_demo_extensions(browser)
