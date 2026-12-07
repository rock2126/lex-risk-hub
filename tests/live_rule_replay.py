"""Replay genuine opening fills in a disposable Live workspace and verify their alert evidence."""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from http_smoke import Browser, setting
from live_readback import ROOT, canonical_time, output


def latest_open(reader, platform):
    for page in range(1, 11):
        batch = reader.request(f"/{platform}/deals?mode=live&page={page}&size=50")
        for row in batch["rows"]:
            if row["action"] not in (0, 1) or row["entryType"] != 0:
                continue
            side = "buy" if row["action"] == 0 else "sell"
            timestamp = canonical_time(
                row["dealTime"], ZoneInfo(batch["serverZone"])
            )
            if not 0.01 <= float(row["lots"]) <= 100000:
                continue
            return dict(
                eventId="fill:" + str(row["ticket"]),
                kind="open",
                login=str(row["login"]),
                symbol=row["symbol"],
                side=side,
                lots=float(row["lots"]),
                currency=row["currency"],
                ticket=str(row["ticket"]),
                positionId=str(row["positionId"]),
                timeUtc=timestamp.isoformat(),
            )
        if page * 50 >= batch["total"]:
            break
    raise RuntimeError(platform + " has no eligible recent opening fill to replay")


def verify(base, project, receipt):
    if not re.fullmatch(r"lex-test-[0-9a-f]{12}", project):
        raise ValueError("Generated verification project required")
    target_port = output(["docker", "port", project + "-web-1", "8080/tcp"])
    if "http://" + target_port != base:
        raise ValueError(
            "Verification endpoint does not match its disposable container"
        )
    deployment = [
        "docker",
        "compose",
        "--env-file",
        str(ROOT / "data/risk-demo.env"),
        "--env-file",
        str(ROOT / "data/live.env"),
    ]
    live_api = output(deployment + ["ps", "-q", "api"])
    config = dict(
        entry.split("=", 1)
        for entry in json.loads(output(["docker", "inspect", live_api]))[0]["Config"][
            "Env"
        ]
    )
    source = Browser("http://" + output(deployment + ["port", "web", "8080"]))
    source.login(config["LEX_ADMIN_USER"], config["LEX_ADMIN_PASSWORD"])
    target = Browser(base)
    target.login("admin", setting("ADMIN_PASSWORD"))
    assert not any(c["enabled"] for c in target.request("/admin/channels?mode=live"))
    schema = next(s for s in target.request("/rules/schemas") if s["type"] == 1)
    results = {}
    platform = "mt5"
    event = latest_open(source, platform)
    source_id = target.request(
        "/admin/sources?mode=live",
        "POST",
        dict(name="Readback " + platform, platform=platform.upper()),
    )["id"]
    params = {f["key"]: f["default"] for f in schema["fields"]}
    params.update(lotThreshold=event["lots"], ignoreDemoAccounts=False)
    rule = dict(
        type=1,
        enabled=True,
        priority="high",
        name="Opening fill boundary " + platform,
        dataSourceId=source_id,
        params=params,
        scopeLogins=[event["login"]],
        **schema["throttle"],
    )
    target.request("/rules?mode=live", "POST", rule)
    path = f"/sources/{source_id}/events?mode=live"
    sent = target.request(path, "POST", [event])
    assert sent == dict(accepted=1, duplicates=0, alerts=1)
    replay = target.request(path, "POST", [event])
    assert replay == dict(accepted=0, duplicates=1, alerts=0)
    selection = urlencode(
        dict(mode="live", source=source_id, ruleName=rule["name"])
    )
    alerts = target.request("/alerts?" + selection)
    assert alerts["total"] == 1
    evidence = target.request(f"/alerts/{alerts['rows'][0]['id']}?mode=live")[
        "event"
    ]
    assert all(
        evidence[key] == event[key]
        for key in (
            "eventId",
            "ticket",
            "login",
            "symbol",
            "side",
            "lots",
            "timeUtc",
        )
    )
    results[platform] = dict(
        sourceFillUtc=event["timeUtc"],
        accepted=sent["accepted"],
        alerts=sent["alerts"],
        duplicateReplay=replay["duplicates"],
        matchedEvidence=True,
    )
    results["checkedAtUtc"] = datetime.now(timezone.utc).isoformat()
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(results, indent=2) + "\n")
    print(
        "Passed: real MT5 opening fills, isolated threshold alerts, source evidence and replay deduplication"
    )


if __name__ == "__main__":
    verify(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
