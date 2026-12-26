"""Exercise a disposable, seeded LEX stack through its public HTTP API."""

import csv
import io
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request


def setting(name, default=None):
    return os.environ.get("LEX_" + name, default)


class Browser:
    def __init__(self, base, observe=None):
        self.base = base
        self.observe = observe
        local = urlsplit(base).hostname in ("localhost", "127.0.0.1", "::1")
        self.http = build_opener(
            ProxyHandler({} if local else None), HTTPCookieProcessor(CookieJar())
        )

    def request(self, path, method="GET", value=None, expected=200, csrf=True):
        headers = {}
        if method != "GET" and csrf:
            token = self.request("/session/csrf")
            headers[token["header"]] = token["token"]
        data = None
        if isinstance(value, bytes):
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            data = value
        elif value is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(value).encode()
        try:
            response = self.http.open(
                Request(
                    self.base + "/api" + path, data=data, headers=headers, method=method
                ),
                timeout=60,
            )
        except HTTPError as error:
            response = error
        with response:
            if self.observe:
                self.observe(method, "/api" + path, response.code)
            assert response.code == expected, (
                method,
                path,
                expected,
                response.code,
                response.read()[:180],
            )
            body = response.read()
            if not body:
                return None
            if response.headers.get_content_type() == "text/csv":
                return list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))
            return (
                json.loads(body)
                if response.headers.get_content_type() == "application/json"
                else body
            )

    def login(self, name, password):
        self.request(
            "/session/login",
            "POST",
            urlencode(dict(username=name, password=password)).encode(),
            expected=200,
        )


def main():
    base = sys.argv[1].rstrip("/")
    browser = Browser(base)
    with browser.http.open(base + "/", timeout=15) as page:
        assert page.headers["X-Content-Type-Options"] == "nosniff"
        assert page.headers["X-Frame-Options"] == "DENY"
        assert page.headers["Referrer-Policy"] == "no-referrer"
        assert page.headers["Cache-Control"] == "no-cache"
        policy = {part.strip() for part in page.headers["Content-Security-Policy"].split(";")}
        for directive in ("script-src 'self'", "frame-ancestors 'none'", "object-src 'none'"):
            assert directive in policy
    try:
        browser.http.open(base + "/assets/removed-chunk.js", timeout=15)
        raise AssertionError("Missing scripts must return 404 without falling back to the application HTML")
    except HTTPError as error:
        with error:
            assert error.code == 404
    browser.request("/dashboard", expected=401)
    browser.login(setting("ADMIN_USER", "admin"), setting("ADMIN_PASSWORD"))
    assert browser.request("/session")["editable"]
    catalog = browser.request("/reports")
    for section in catalog:
        page = browser.request(
            f"/reports/{section['dataset']}/{section['name']}?size=1"
        )
        assert len(page["rows"]) == min(1, page["total"])
    closed = browser.request("/reports/hub-report/positions?size=1")
    assert closed["total"] > 1000
    for dataset in ("hub-open", "hub-report"):
        basepath = f"/reports/{dataset}/positions"
        for scope in ("", "symbol=EURUSD", "symbol=NO_SUCH_SYMBOL_FOR_TEST"):
            combined = browser.request(basepath + "/metrics?includeSymbols=true&" + scope)
            assert combined.pop("symbols") == browser.request(basepath + "/breakdown?" + scope)
            assert combined == browser.request(basepath + "/metrics?" + scope)
        order = "sort=closeTimeUtc&directionOrder=desc&" if dataset == "hub-report" else ""
        first = browser.request(basepath + "?" + order + "size=50")
        second = browser.request(basepath + "?" + order + "size=50&page=2")
        larger = browser.request(basepath + "?" + order + "size=100")
        assert first["total"] == second["total"] == larger["total"]
        assert first["rows"] + second["rows"] == larger["rows"]
    login = str(closed["rows"][0]["login"])
    result = browser.request("/reports/hub-report/positions?login=" + login + "&size=1")
    export = browser.request("/reports/hub-report/positions/csv?login=" + login)
    assert len(export) - 1 == result["total"]
    assert int(export[1][export[0].index("holdingSeconds")]) == result["rows"][0]["holdingSeconds"]
    assert all(row[export[0].index("login")] == login for row in export[1:])
    browser.request("/reports/hub-open/positions?size=-1", expected=400)
    browser.request("/reports/missing/page", expected=404)

    lp = dict(
        label="Test LP " + secrets.token_hex(5),
        beginning="1000",
        netDeposit="40",
        manualCurrent="1065.25",
    )
    browser.request("/liquidity", "POST", lp)
    account = next(
        row for row in browser.request("/liquidity") if row["label"] == lp["label"]
    )
    assert account["pnl"] == 25.25
    url = f"/liquidity/{account['id']}"
    browser.request(url + "?mode=live", "PUT", dict(lp, revision=1), expected=409)
    browser.request(url, "PUT", dict(lp, manualCurrent="1060", revision=1))
    browser.request(url, "PUT", dict(lp, revision=1), expected=409)
    browser.request(url + "?revision=2", "DELETE")
    assert not any(row["id"] == account["id"] for row in browser.request("/liquidity"))

    schemas = browser.request("/rules/schemas")
    assert len(schemas) == 34
    schema = next(s for s in schemas if s["type"] == 1)
    rule = dict(
        type=1,
        name="Contract test " + secrets.token_hex(4),
        enabled=True,
        priority="high",
        dataSourceId=2,
        params={f["key"]: f["default"] for f in schema["fields"]},
        scopeLogins=["99999888"],
        **schema["throttle"],
    )
    browser.request("/rules", "POST", rule, expected=403, csrf=False)
    identity = browser.request("/rules", "POST", rule)
    url = f"/rules/{identity['id']}?revision=1"
    browser.request(url, "PUT", dict(rule, params={"lotThreshold": -2}), expected=400)
    rule["name"] += " updated"
    browser.request(url, "PUT", rule)
    browser.request(url, "PUT", rule, expected=409)

    event = dict(
        eventId="smoke-" + secrets.token_hex(6),
        kind="open",
        timeUtc=datetime.now(timezone.utc).isoformat(),
        login="99999888",
        symbol="XAUUSD",
        side="buy",
        lots=3,
        currency="USD",
        ticket="smoke-ticket",
    )
    sent = browser.request("/sources/2/events", "POST", [event])
    assert sent["accepted"] == 1 and sent["alerts"] >= 1
    replay = browser.request("/sources/2/events", "POST", [event])
    assert replay == {"accepted": 0, "duplicates": 1, "alerts": 0}
    browser.request("/sources/2/events", "POST", [dict(event, lots=5)], expected=409)
    alerts = browser.request("/alerts?" + urlencode({"keyword": rule["name"]}))
    alert = alerts["rows"][0]
    scope = urlencode(
        {"alertId": alert["id"], "priority": "high", "login": event["login"]}
    )
    assert browser.request("/alerts?" + scope)["queues"] == {"pending": 1}
    assert len(browser.request("/alerts/csv?" + scope)) == 2
    assert browser.request("/alerts/mark-viewed?" + scope + "&mode=live", "POST") == {
        "updated": 0
    }
    assert browser.request("/alerts/mark-viewed?" + scope, "POST") == {"updated": 1}
    assert browser.request("/alerts/mark-viewed?" + scope, "POST") == {"updated": 0}
    alert = browser.request("/alerts?" + scope)["rows"][0]
    assert alert["status"] == "viewed"
    browser.request(
        f"/alerts/{alert['id']}",
        "PUT",
        dict(revision=alert["revision"], status="handled", note="Integration test"),
    )
    browser.request(
        f"/alerts/{alert['id']}",
        "PUT",
        dict(revision=alert["revision"], status="ignored"),
        expected=409,
    )
    assert (
        browser.request(f"/alerts/{alert['id']}")["event"]["eventId"]
        == event["eventId"]
    )
    browser.request(f"/rules/{identity['id']}?revision=2", "DELETE")
    assert browser.request("/audit")

    if setting("VIEWER_PASSWORD"):
        viewer = Browser(base)
        viewer.login("viewer", setting("VIEWER_PASSWORD"))
        assert not viewer.request("/session")["editable"]
        viewer.request("/dashboard")
        viewer.request("/rules", "POST", rule, expected=403)
    browser.request("/session/logout", "POST", expected=200)
    browser.request("/alerts", expected=401)
    print(
        f"Passed: authentication, roles, CSRF, {len(catalog)} report sections, CSV, 34 schemas, rule revisions, ingestion, alert handling, audit, logout"
    )


if __name__ == "__main__":
    main()
