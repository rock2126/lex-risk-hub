"""Compare every imported alert field and exercise isolated administration and mode boundaries."""

from demo_reference import mt5_labels, reference_csv
import gzip
import json
import sys
import uuid
from pathlib import Path
from urllib.parse import urlencode

from http_smoke import Browser, setting

ROOT = Path(__file__).resolve().parents[1]
FIELDS = "id dataSourceName priority platform ruleTypeName ruleName tradeAccount accountName groupName symbol currency valueText summary triggerTimeUtc serverTime tzLabel status assignee handledByName handledAt note".split()


def alert_contract(api, portable=False):
    exported = api.request("/alerts/csv?layout=console")
    by_id = {row[0]: row for row in exported[1:]}
    count = 0
    fixture = ROOT / ("fixtures/bundle" if portable else "data/risk-fixtures")
    with gzip.open(fixture / "demo.ndjson.gz", "rt") as seed:
        for kind, row in map(json.loads, seed):
            if kind != "alert":
                continue
            expected = []
            for key in FIELDS:
                value = str(row[key]) if row.get(key) is not None else ""
                if key in ("triggerTimeUtc", "serverTime", "handledAt"):
                    value = value.replace("T", " ")[:19]
                if key == "priority":
                    value = value.capitalize()
                if value.startswith(("=", "+", "@", "-", "\t", "\r")):
                    value = "'" + value
                expected.append(mt5_labels(value))
            assert by_id[str(row["id"])] == expected, (
                key,
                [
                    i
                    for i, (a, b) in enumerate(zip(by_id[str(row["id"])], expected))
                    if a != b
                ],
            )
            count += 1
    assert count > 0
    overlap = 0
    if not portable:
        with (ROOT / "reference/live-audit/alerts-current.csv").open(
            encoding="utf-8-sig", newline=""
        ) as capture:
            reader = reference_csv(capture)
            assert next(reader) == exported[0]
            for row in reader:
                if row[0] in by_id:
                    assert by_id[row[0]] == row
                    overlap += 1
        assert overlap and count
    sample = next(row for row in exported[1:] if row[3] == "MT5" and row[6] and row[5])
    query = urlencode(
        dict(
            platform="MT5",
            product="RG",
            ruleName=sample[5],
            login=sample[6],
            alertId=sample[0],
        )
    )
    assert api.request("/alerts?" + query)["total"] == 1
    assert api.request("/alerts/csv?layout=console&" + query)[1:] == [sample]
    assert api.request(
        "/alerts?after=2031-01-01T12:00:00&before=2031-01-01T11:59:00", expected=400
    )
    comparison = "distributed fixture" if portable else f"{overlap} original CSV matches"
    print(f"Passed: {count} complete 21-column alert rows, {comparison}, combined filters")


def administration(api, viewer):
    company = dict(
        code="QA",
        name="QA Company",
        active=True,
        products=["HUB", "RG"],
        platforms=["MT5"],
        maxMt5Sources=2,
        revision=0,
    )
    api.request("/admin/companies", "POST", company)
    org = next(c for c in api.request("/admin/companies") if c["code"] == "QA")
    api.request("/admin/companies", "POST", company, expected=409)
    updated = dict(company, name="QA Revised", revision=org["revision"])
    api.request(f"/admin/companies/{org['id']}", "PUT", updated)
    assert any(c["name"] == "QA Revised" for c in api.request("/admin/companies"))

    for kind, initial, revised, key in (
        (
            "category",
            dict(category="Metals", pattern="QA-ONLY", priority=1),
            dict(priority=2),
            "pattern",
        ),
        (
            "profile",
            dict(name="QA", groups=["QA-GROUP"]),
            dict(groups=["QA-UPDATED"]),
            "name",
        ),
    ):
        route = "/settings/" + kind
        api.request(route, "POST", initial)
        row = next(r for r in api.request(route) if r[key] == initial[key])
        item = f"{route}/{row['id']}"
        api.request(
            item + "?revision=" + str(row["revision"]), "PUT", dict(initial, **revised)
        )
        changed = next(r for r in api.request(route) if r["id"] == row["id"])
        assert all(changed[k] == v for k, v in revised.items())
        api.request(item + "?revision=" + str(changed["revision"]), "DELETE")
        assert all(r["id"] != row["id"] for r in api.request(route))
    service = dict(
        name="QA SMTP",
        host="localhost",
        port=2525,
        useTls=True,
        user="qa",
        password="fixture-only",
        verifiedSenders=["qa@example.invalid"],
        assignedCompanyIds=[org["id"]],
        revision=0,
    )
    api.request("/admin/mail-services", "POST", service)
    saved = next(
        x for x in api.request("/admin/mail-services") if x["name"] == service["name"]
    )
    assert (
        saved["hasPassword"]
        and saved["assignedCompanyIds"] == [org["id"]]
        and "password" not in saved
    )
    route = "/admin/mail-services/" + str(saved["id"])
    api.request(route, "PUT", dict(saved, name="QA update"))
    api.request(route, "PUT", saved, expected=409)
    api.request(
        route, "PUT", dict(saved, revision=2, host="other.invalid"), expected=400
    )
    api.request(route, "PUT", dict(saved, revision=2, clearPassword=True))
    assert not next(
        x for x in api.request("/admin/mail-services") if x["id"] == saved["id"]
    )["hasPassword"]
    assert not api.request("/admin/mail-services?mode=live")
    api.request("/admin/mail-services?mode=live", "POST", service, expected=400)
    assert not api.request("/admin/mail-services?mode=live")
    api.request(route + "?revision=3", "DELETE")
    policy = api.request("/admin/policy")
    api.request("/admin/policy", "PUT", dict(policy, refreshSec=90))
    assert api.request("/session/policy")["refreshSec"] == 90
    assert api.request("/session/policy?mode=live")["refreshSec"] == 30
    api.request("/admin/policy", "PUT", policy, expected=409)
    limits = api.request("/exposure-limits")
    row = next(r for r in limits if r["absUsd"] > 0)
    url = "/exposure-limits/" + row["core"]
    viewer.request(url, "PUT", dict(limitUsd=1, revision=row["revision"]), expected=403)
    api.request(url, "PUT", dict(limitUsd=row["absUsd"], revision=row["revision"]))
    checked = next(
        r for r in api.request("/exposure-limits") if r["core"] == row["core"]
    )
    assert checked["utilisationPct"] == 100 and checked["status"] == "breach"
    api.request(url, "PUT", dict(limitUsd=None, revision=row["revision"]), expected=409)
    api.request(url, "PUT", dict(limitUsd=None, revision=checked["revision"]))
    assert (
        next(r for r in api.request("/exposure-limits") if r["core"] == row["core"])[
            "limitSource"
        ]
        == "def"
    )
    unavailable = api.request("/exposure-limits?mode=live", expected=503)
    assert b"SNAPSHOT_UNCONFIGURED" in unavailable
    routing = "/routing-rules"
    assert len(api.request(routing)) == 6 and api.request(routing + "?mode=live") == []
    assert api.request(routing + "/preview")["fraction"] == 0
    assert api.request(routing + "/preview?symbol=XAUUSD.m")["fraction"] == 0.75
    assert (
        api.request(routing + "/preview?security=Metals&symbol=SILVER")["fraction"]
        == 0.5
    )
    assert (
        api.request(
            routing
            + "/preview?"
            + urlencode({"group": r"real\USD\A", "symbol": "EURUSD"})
        )["fraction"]
        == 1
    )
    rule = dict(
        priority=0,
        groupPattern=r"real\*\VIP?",
        enabled=True,
        fractionA=0.85,
        note="isolated regression",
    )
    viewer.request(routing, "POST", rule, expected=403)
    api.request(routing, "POST", dict(rule, fractionA=1.1), expected=400)
    created = api.request(routing, "POST", rule)
    path = routing + "/" + str(created)
    probe = routing + "/preview?" + urlencode(dict(group=r"real\EUR\VIP1"))
    assert (
        api.request(probe)["matchedRuleId"] == created
        and api.request(probe)["fraction"] == 0.85
    )
    api.request(path + "?revision=1&mode=live", "PUT", rule, expected=404)
    api.request(path + "?revision=1", "PUT", dict(rule, enabled=False))
    api.request(path + "?revision=1", "DELETE", expected=409)
    assert api.request(probe)["fraction"] == 0
    api.request(path + "?revision=2", "DELETE")
    revisions = api.request(path + "/history")
    assert [r["revision"] for r in revisions] == [3, 2, 1] and revisions[0]["deleted"]
    api.request(path + "/history?mode=live", expected=404)
    for path in ("/admin/companies", "/admin/mail-services", "/admin/policy"):
        viewer.request(path, expected=403)
    print(
        "Passed: administrative permissions, revisions, mode isolation, sender scope rollback and password lifecycle"
    )


def registration_and_clones(api, viewer):
    rules = api.request("/rules")
    source = rules[0]["dataSourceId"]
    source_platform = next(
        s["platform"] for s in api.request("/sources") if s["id"] == source
    )
    entry = dict(name="QA source", platform=source_platform)
    viewer.request("/admin/sources", "POST", entry, expected=403)
    target = api.request("/admin/sources", "POST", entry)["id"]
    api.request("/admin/sources", "POST", entry, expected=409)
    originals = [r for r in rules if r["dataSourceId"] == source][:2]
    revisions = {str(r["id"]): r["revision"] for r in originals}
    request = dict(
        requestId=str(uuid.uuid4()), source=source, target=target, revisions=revisions
    )
    viewer.request("/rules/clones", "POST", request, expected=403)
    api.request("/rules/clones?mode=live", "POST", request, expected=404)
    stale = dict(revisions)
    stale[str(max(r["id"] for r in originals))] = -1
    api.request("/rules/clones", "POST", dict(request, revisions=stale), expected=409)
    assert len(api.request("/rules")) == len(rules)
    ids = api.request("/rules/clones", "POST", request)
    assert len(ids) == len(originals)
    assert api.request("/rules/clones", "POST", request) == ids
    api.request("/rules/clones", "POST", dict(request, target=source), expected=409)
    cloned = [r for r in api.request("/rules") if r["id"] in ids]
    assert all(r["dataSourceId"] == target and not r["enabled"] for r in cloned)
    single = dict(
        request,
        requestId=str(uuid.uuid4()),
        revisions={str(originals[0]["id"]): originals[0]["revision"]},
        name="QA copy",
    )
    (single_id,) = api.request("/rules/clones", "POST", single)
    other = api.request(
        "/admin/sources",
        "POST",
        dict(
            name="QA different platform",
            platform="qa_feed",
        ),
    )["id"]
    registered = next(s for s in api.request("/sources/options") if s["id"] == other)
    assert registered["platform"] == "QA_FEED"
    api.request("/admin/sources", "POST", dict(name="Retired platform test", platform="MT4"), expected=400)
    event = dict(
        eventId="cross-platform-symbol", kind="open", side="buy", login="42",
        symbol="QA_SYMBOL", symbolPath=r"QA\QA_SYMBOL", lots=1, digits=3,
        unitsPerLot=10, profitCurrency="USD", timeUtc="2026-12-01T10:00:00Z",
    )
    api.request(f"/sources/{other}/events", "POST", [event])
    catalog = api.request(f"/reports/products/{other}/directory")
    assert catalog == dict(origin="observed", products=[dict(
        symbol="QA_SYMBOL", path=event["symbolPath"], category="QA", digits=3,
        contractSize=10, currencyProfit="USD",
    )])
    api.request(
        "/rules/clones",
        "POST",
        dict(single, requestId=str(uuid.uuid4()), target=other),
        expected=400,
    )
    update = dict(name=entry["name"], active=False, revision=1)
    api.request(f"/admin/sources/{target}?mode=live", "PUT", update, expected=404)
    api.request(f"/admin/sources/{target}", "PUT", update)
    api.request(f"/admin/sources/{target}", "PUT", update, expected=409)
    api.request(f"/sources/{target}/events", "POST", [], expected=409)
    assert target not in [s["id"] for s in api.request("/sources/options")]
    api.request(
        "/rules/clones",
        "POST",
        dict(request, requestId=str(uuid.uuid4())),
        expected=400,
    )
    for rule_id in ids + [single_id]:
        api.request(f"/rules/{rule_id}?revision=1", "DELETE")
    print(
        "Passed: source lifecycle, role and mode boundaries, atomic rule cloning, retries and conflicts"
    )


if __name__ == "__main__":
    api = Browser(sys.argv[1])
    api.login("admin", setting("ADMIN_PASSWORD"))
    viewer = Browser(sys.argv[1])
    viewer.login("viewer", setting("VIEWER_PASSWORD"))
    alert_contract(api, portable="--portable" in sys.argv[2:])
    administration(api, viewer)
    registration_and_clones(api, viewer)
