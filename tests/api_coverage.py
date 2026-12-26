"""Match observed gateway responses to Spring's registered method/path pairs."""

import argparse
import json
import re
import subprocess
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from http_smoke import Browser, setting

ROOT = Path(__file__).resolve().parents[1]
MAPPINGS = ROOT / "backend/target/api-routes.json"
REQUEST = re.compile(r'"(GET|POST|PUT|DELETE|PATCH) (/api/[^ ]*) HTTP/[\d.]+" (\d{3}) ')
LIVE_REPORTS = {
    "mt5": "accounts positions orders symbols groups currencies exposure deals closed cash daily pnl company-pnl clients country eod",
}


def match_requests(inventory, requests):
    # Spring chooses literal routes ahead of path-variable fallbacks.
    routes = sorted(inventory, key=lambda r: (r.count("{"), -len(r)))
    patterns = [
        (r, re.compile(re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(r)))) for r in routes
    ]
    observed = defaultdict(set)
    for method, target, status in requests:
        route = method + " " + urlsplit(target).path
        match = next(
            (name for name, pattern in patterns if pattern.fullmatch(route)), None
        )
        if match:
            observed[match].add(int(status))
    return {r: sorted(codes) for r, codes in sorted(observed.items())}


def gateway_coverage(compose, inventory, since=None, env=None):
    logs = subprocess.check_output(
        compose
        + ["logs", "--no-log-prefix", "--no-color"]
        + (["--since", since] if since else [])
        + ["web"],
        cwd=ROOT,
        env=env,
        text=True,
    )
    return match_requests(inventory, REQUEST.findall(logs))


def check_live(api, date=None):
    validated = []
    date = date or (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    for prefix, kinds in LIVE_REPORTS.items():
        for kind in kinds.split():
            query = "?mode=live"
            if kind in {
                "deals",
                "closed",
                "cash",
                "daily",
                "pnl",
                "company-pnl",
                "clients",
                "country",
            }:
                query += "&from=" + date + "&to=" + date
            path = "/" + prefix + "/" + kind
            page = api.request(path + query + "&size=1")
            assert isinstance(page["total"], int) and len(page["rows"]) <= 1, path
            csv = api.request(path + "/csv" + query)
            assert csv and csv[0], path
            assert len(csv) - 1 == page["total"], path
            validated += ["GET /api" + path, "GET /api" + path + "/csv"]
    return validated


def check_extra_reads(api):
    scope = "?scope=%5B%22%22%2C%22%22%2C%22%22%5D"
    dates = "&from=2026-11-25&to=2026-12-01"
    special = {
        "/mt5/dealer/closed-report": "?mode=live&fromAt=2026-12-02T00:00&toAt=2026-12-02T23:59&lookbackDays=30",
        "/sources/connections": "?mode=live",
        "/alerts/risk-exceptions": "?mode=live",
        **{"/mt5/dealer/" + kind: "?mode=live" + dates for kind in ("fills", "gateway-fills", "cash", "reconciliation")},
        **{"/mt5/dealer/" + kind: "?mode=live" for kind in ("accounts", "positions", "eod")},
        "/reports/hub-account/customers": "?q=100001",
        "/reports/hub-account/customers/csv": "?q=100001",
        "/reports/dealer-capture": "?name=ab-recon",
        "/reports/hub-clients/periods/rows": "?" + dates[1:],
        "/reports/hub-clients/periods/report-facts": "?" + dates[1:],
        "/mt5/dealer/search": "?mode=live&term=7",
        "/mt5/country-analysis/options": "?mode=live",
        "/mt5/country-analysis/facts": "?mode=live" + dates,
        "/reports/hub-currency/symbols": scope,
        "/reports/hub-risk/book-turnover": scope,
        "/reports/hub-currency/exposure.csv": scope,
        "/reports/hub-daily/series": scope + dates,
        "/reports/hub-daily/series/csv": scope + dates,
        "/rules/source-requirements": "?source=103&mode=live",
        "/rules/scope-options": "?source=2",
    }
    # All parameterless reads are tested on the running installation.
    routes = json.loads(MAPPINGS.read_text())
    for route in routes:
        if route.startswith("GET ") and "{" not in route:
            path = route.removeprefix("GET /api")
            if path != "/alerts/stream":
                api.request(path + special.get(path, ""))
    for section in api.request("/reports"):
        path = f"/reports/{section['dataset']}/{section['name']}"
        api.request(path + "?size=1")
        api.request(path + "/csv")
    alert = api.request("/alerts?size=1")["rows"][0]
    api.request("/alerts/" + str(alert["id"]))
    account = api.request("/reports/trading-accounts?size=1")["rows"][0]
    api.request(f"/alerts/accounts/{account['dataSourceId']}/{account['login']}")
    for path in (
        "/reports/hub-country/selection.csv",
        "/reports/hub-open/positions/metrics",
        "/reports/hub-open/positions/by-account.csv",
        "/reports/hub-open/positions/breakdown?dimension=symbol",
        "/reports/hub-eodpos/rows/chart",
        "/reports/products/2/categories",
        "/reports/products/2/directory",
        "/settings/category",
        "/settings/category/options",
        "/reports/hub-report/positions/server-options",
        "/settings/category/resolve?symbol=EURUSD",
        "/sources/103/snapshot?mode=live&size=1",
        "/reports/hub-recent/details/sections",
    ):
        api.request(path)
    rule = api.request("/routing-rules")[0]
    api.request(f"/routing-rules/{rule['id']}/history")
    boards = api.request("/reports/hub-recent/details?section=recent-pnl")
    api.request("/reports/hub-recent/details/" + str(boards[0]["id"]))
    dated = next(b for b in boards if b["query"].get("from") and b["query"].get("to"))
    api.request("/reports/hub-recent/boards.csv?captureId=" + str(dated["id"]))
    user = next(
        (u for u in api.request("/users") if u.get("role") == "COMPANY_READER"), None
    )
    if user:
        api.request(f"/users/{user['id']}/company-access")
    login = api.request("/mt5/accounts?mode=live&size=1")["rows"][0]["login"]
    for suffix in ("", "/csv"):
        api.request(f"/analysis/markout/103{suffix}?mode=live&login={login}")
    with api.http.open(api.base + "/api/alerts/stream?mode=demo", timeout=15) as stream:
        assert stream.status == 200 and b"ready" in stream.readline()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--isolated",
        type=Path,
        required=True,
        help="Gateway observations from tools/verify.py",
    )
    parser.add_argument("--out", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--base", help="Explicit URL of the running local Compose installation")
    source.add_argument("--fixture", type=Path,
                        help="Offline merge using tests/mt5_snapshot_smoke.py --api-observations")
    args = parser.parse_args()
    routes = json.loads(MAPPINGS.read_text())
    if args.fixture:
        fixture = json.loads(args.fixture.read_text())
        variants = fixture["liveReportVariants"]
        expected = {
            "GET /api/" + prefix + "/" + kind + suffix
            for prefix, kinds in LIVE_REPORTS.items()
            for kind in kinds.split() for suffix in ("", "/csv")
        }
        if set(variants) != expected or len(variants) != len(expected):
            raise SystemExit("Incomplete Live report observations")
        return write_receipt(routes, variants, fixture["observations"], json.loads(args.isolated.read_text()),
                             args.out, origin="fixture")
    if urlsplit(args.base).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("The coverage helper only supports installations on the local host")
    started = datetime.now(timezone.utc).isoformat()
    api = Browser(args.base)
    api.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))
    live_reports = check_live(api)
    check_extra_reads(api)
    deployed = gateway_coverage(
        [
            "docker",
            "compose",
            "--env-file",
            ".env",
        ],
        routes,
        started,
    )
    write_receipt(routes, live_reports, deployed, json.loads(args.isolated.read_text()), args.out)


def write_receipt(routes, live_reports, observed, isolated, output, origin="deployed"):
    covered = {
        r for r in routes if 200 in observed.get(r, []) or 200 in isolated.get(r, [])
    }
    missing = sorted(set(routes) - covered)
    receipt = dict(
        checkedAtUtc=datetime.now(timezone.utc).isoformat(),
        registered=len(routes),
        verified200=len(covered),
        missing=missing,
        liveReportVariants=live_reports,
        isolated=isolated,
    )
    receipt[origin] = observed
    output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        f"HTTP 200 for {len(covered)}/{len(routes)} registered method/path pairs and {len(live_reports)} Live report variants."
    )
    if missing:
        raise SystemExit("Missing success cases: " + ", ".join(missing))


if __name__ == "__main__":
    main()
