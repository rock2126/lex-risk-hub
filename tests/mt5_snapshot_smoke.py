"""Run MT5 cursor, rollback and workspace-isolation checks against a disposable MySQL instance."""

import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from http_smoke import Browser
from api_coverage import check_live, match_requests, MAPPINGS
from mt5_source_fixture import configure_native, verify_native, verify_manager

ROOT = Path(__file__).resolve().parents[1]


def eventually(check, timeout=55):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.3)
    raise AssertionError("Timed out waiting for " + check.__name__)


def verify_linked_and_dormant(api, mysql):
    schemas = {row["type"]: row for row in api.request("/rules/schemas")}
    path = "/rules?mode=live"
    required = api.request("/rules/source-requirements?mode=live&source=103")
    assert all(str(kind) not in required for kind in (66, 69, 74, 79))

    def rule(kind, name, **overrides):
        schema = schemas[kind]
        params = {f["key"]: f["default"] for f in schema["fields"]}
        api.request(path, "POST", dict(type=kind, name=name, enabled=True, priority="high",
                    dataSourceId=103, params=dict(params, **overrides), **schema["throttle"]))

    mysql("""
        USE snapshot;
        ALTER TABLE mt5_users ADD ClientID bigint, ADD Email varchar(100), ADD ID varchar(80),
          ADD Registration datetime;
        CREATE TABLE mt5_clients(ClientID bigint PRIMARY KEY,ContactEmail varchar(100),PersonDocumentNumber varchar(80));
        INSERT INTO mt5_clients VALUES (1,' Fixture@Example.invalid ','');
        UPDATE mt5_users SET ClientID=1,Registration='2025-01-01' WHERE Login=7;
        INSERT INTO mt5_users VALUES (8,'cents','test',NULL,'fixture@example.invalid',NULL,'2025-01-01');
        INSERT INTO mt5_groups VALUES ('cents','USC');
        INSERT INTO mt5_accounts SELECT 8,Balance,Equity,Margin,MarginFree,MarginLevel,100,Profit,Floating FROM mt5_accounts WHERE Login=7;
        UPDATE mt5_accounts SET Credit=1,Profit=10,Floating=7.50,Equity=Balance+1+7.50 WHERE Login=7;
        INSERT INTO mt5_positions SELECT 9,8,Symbol,1,VolumeExt*100,PriceOpen,PriceCurrent,Profit,
          Storage,PriceSL,PriceTP,ContractSize,TimeCreateMsc,TimeUpdateMsc,RateProfit FROM mt5_positions WHERE Position=8;
    """)
    rule(66, "Linked hedge")
    rule(69, "Bonus hedge", minCreditUsd=0)
    rule(69, "Below USD threshold", minCreditUsd=2)
    rule(74, "Dormant covered", dormantDays=7, activityHours=24, lotsAbove=1)
    rule(74, "Dormant insufficient", dormantDays=60, activityHours=24, lotsAbove=1)
    # Both accounts reactivate, but login 7 traded during the quiet window.
    mysql("""
        USE snapshot;
        START TRANSACTION;
        INSERT INTO mt5_deals_2026 SELECT 101,101,8,Symbol,0,0,Reason,Price,30000000000,0,0,0,0,0,
            '2026-01-14 13:00:00',ContractSize,RateProfit,PricePosition,PriceSL,PriceTP FROM mt5_deals_2026 WHERE Deal=10;
        INSERT INTO mt5_deals_2026 SELECT 102,102,7,Symbol,0,0,Reason,Price,300000000,0,0,0,0,0,
            '2026-01-14 13:00:01',ContractSize,RateProfit,PricePosition,PriceSL,PriceTP FROM mt5_deals_2026 WHERE Deal=10;
        INSERT INTO mt5_deals_2026 SELECT 100,100,7,Symbol,0,0,Reason,Price,100000000,0,0,0,0,0,
            '2026-01-10 13:00:00',ContractSize,RateProfit,PricePosition,PriceSL,PriceTP FROM mt5_deals_2026 WHERE Deal=10;
        COMMIT;
    """)

    def alerts(name):
        from urllib.parse import urlencode
        return api.request("/alerts?" + urlencode(dict(mode="live", ruleName=name)))["rows"]

    eventually(lambda: bool(alerts("Linked hedge")) and bool(alerts("Bonus hedge")))
    eventually(lambda: bool(alerts("Dormant covered")))
    assert {str(row["login"]) for row in alerts("Dormant covered")} == {"8"}
    assert not alerts("Below USD threshold") and not alerts("Dormant insufficient")
    # Twelve fills of one historical order, including a sell reversal, use one peer baseline.
    mysql("""
        USE snapshot;
        INSERT INTO mt5_orders_2025 (`Order`,Login,Symbol,PriceOrder) VALUES (300,7,'EURUSD',1.05);
        INSERT INTO mt5_orders_2026 (`Order`,Login,Symbol,PriceOrder) VALUES (301,8,'EURUSD',1.05);
        INSERT INTO mt5_deals_2026(Deal,`Order`,Login,Symbol,TimeMsc,Price,Action,Entry,VolumeExt,
            VolumeClosedExt,PositionID,ContractSize,RateProfit)
        WITH RECURSIVE n AS (SELECT 0 i UNION ALL SELECT i+1 FROM n WHERE i<12)
        SELECT 300+i,IF(i=12,301,300),IF(i=12,8,7),'EURUSD','2026-01-14 14:00:00',
          CASE WHEN i=12 THEN 1.05 WHEN i=11 THEN 1.06 ELSE 1.04 END,
          IF(i=11,1,0),IF(i=11,2,0),100000000,0,300+i,100000,1 FROM n;
    """)
    rule(79, "Snapshot slippage", minFills=10)
    eventually(lambda: bool(alerts("Snapshot slippage")))
    detail=api.request(f"/alerts/{alerts('Snapshot slippage')[0]['id']}?mode=live")
    assert detail["event"]["better"] == 12 and detail["event"]["worse"] == 0
    assert detail["event"]["priceBasis"] == "MT5_ORDER_PRICE"
    report=api.request("/mt5/country-analysis/facts?mode=live&from=2026-01-06&to=2026-01-06")
    assert len(report["trades"]) == 1 and report["trades"][0]["pnlUsd"] == -44
    print("Passed: snapshot slippage, prior-year order, split fills, sell reversal and country P&L")
    print("Passed: linked accounts, USD/USC bonus, historical dormancy and incomplete window")


def verify_daily_position_report(api, mysql):
    # The position was closed before the next inventory poll. Only the previous daily report
    # supplies its opening valuation. An older report must not enter the calculation.
    mysql("""
        USE snapshot;
        CREATE TABLE mt5_daily_positions (Datetime bigint, Login bigint, Position bigint,
            Symbol varchar(30), Action int, VolumeExt bigint, Profit decimal(18,2));
        CREATE TABLE mt5_daily_2026 (Datetime bigint, Login bigint, Currency varchar(12));
        SET @report=TIMESTAMPDIFF(SECOND,'1970-01-01','2026-01-14 23:59:59');
        INSERT INTO mt5_daily_2026 VALUES (@report,7,'USD'),(@report-86400,7,'USD');
        INSERT INTO mt5_daily_positions VALUES
            (@report,7,1200,'EODTEST',0,100000000,50),(@report-86400,7,1200,'EODTEST',0,100000000,7);
        INSERT INTO mt5_deals_2026 (Deal,PositionID,Login,Symbol,Action,Entry,Price,VolumeExt,
            VolumeClosedExt,Profit,TimeMsc,ContractSize,RateProfit)
        VALUES (1200,1200,7,'EODTEST',0,0,1,100000000,0,0,'2026-01-14 15:00:00',1,1),
               (1201,1200,7,'EODTEST',1,1,2,100000000,100000000,60,'2026-01-15 09:00:00',1,1);
    """)
    schema = next(s for s in api.request("/rules/schemas") if s["type"] == 12)
    params = {f["key"]: f["default"] for f in schema["fields"]}
    params.update(mode="full", caliber="company", upperPnl=5, lowerPnl=-5)
    api.request("/rules?mode=live", "POST", dict(type=12, name="Daily report fixture", enabled=True,
                priority="high", dataSourceId=103, scopeSymbols=["EODTEST"], params=params, **schema["throttle"]))
    def matches():
        rows = api.request("/alerts?mode=live&ruleName=Daily%20report%20fixture")["rows"]
        return any(float(api.request(f"/alerts/{r['id']}?mode=live")["metric"]) == -10 for r in rows)
    eventually(matches)
    print("Passed: broker daily position report after full close, prior-day selection and company P&L")


def verify_dealer_reports(api):
    window = "?mode=live&from=2026-01-06&to=2026-01-06"
    fills = api.request("/mt5/dealer/fills" + window + "&login=7")
    assert len(fills) == 1 and fills[0]["pnlUsd"] == -44
    assert fills[0]["book"] == "b" and fills[0]["server"]
    positions = api.request("/mt5/dealer/positions?mode=live")
    assert any(row["netUnits"] < 0 for row in positions)
    accounts = api.request("/mt5/dealer/accounts?mode=live")
    account = next(row for row in accounts if str(row["login"]) == "7")
    assert account["floating"] == account["floatingUsd"] == 7.50
    path = "/routing-rules/attribution/events"
    record = dict(login=7, direction="B2A", transferredLots=1, fractionAfter=1,
                  eventTime="2026-01-06 10:00:00", note="fixture")
    api.request(path + "?mode=live", "POST", record)
    rows = api.request(path + "?mode=live")
    assert len(rows) == 1
    row = rows[0]
    target = path + "/" + str(row["id"]) + "?mode=live&revision="
    api.request(target + "1", "PUT", {"fractionAfter": 0.5})
    api.request(target + "1", "DELETE", expected=409)
    api.request(target + "2", "DELETE")
    assert not api.request(path + "?mode=live")
    snapshots = api.request("/reports/hub-abadmin/local-snapshots?mode=live")
    assert [r["triggerAction"] for r in snapshots] == ["delete", "update", "create"]
    assert all(r["floating"] == 7.50 for r in snapshots)
    assert all(r["positionsCount"] and r["groupAtCapture"] == "real" for r in snapshots)
    assert not api.request("/reports/hub-abadmin/local-snapshots?mode=demo")
    api.request(path + "?mode=live", "POST", dict(record, login=999999), expected=400)
    assert not api.request(path + "?mode=live")
    print("Passed: Live dealer ledger, attribution revisions, snapshots, rollback and mode isolation")


def configure_snapshot(api, jdbc, mysql, source):
    endpoint = "/admin/sources/mt5-snapshot/103?mode=live"
    initial = api.request(endpoint)
    assert not initial["hasPassword"] and not source()["configured"]
    scope = "/rules/scope-options?mode=live&source=103"
    assert not api.request(scope)["symbols"]
    config = dict(name=initial["name"], revision=initial["revision"], active=True,
                  jdbcUrl=jdbc + "snapshot", username="snapshot_reader", password="fixture_reader",
                  sslMode="REQUIRED", serverZone="Europe/Helsinki")
    api.request(endpoint, "PUT", dict(config, password=""), expected=400)
    api.request(endpoint, "PUT", dict(config, serverZone="not-a-zone"), expected=400)
    mysql("RENAME TABLE snapshot.mt5_orders TO snapshot.missing_orders")
    api.request(endpoint, "PUT", config, expected=502)
    assert api.request(endpoint) == initial and not source()["configured"]
    mysql("RENAME TABLE snapshot.missing_orders TO snapshot.mt5_orders")
    api.request(endpoint, "PUT", config)
    saved = api.request(endpoint)
    assert saved["hasPassword"] and "password" not in saved
    assert saved["revision"] == initial["revision"] + 1
    api.request(endpoint, "PUT", config, expected=409)
    for changes in (dict(username="other"), dict(sslMode="DISABLED"), dict(jdbcUrl=jdbc + "other")):
        api.request(endpoint, "PUT", dict(saved, **changes), expected=400)
    assert api.request(endpoint) == saved
    api.request(endpoint, "PUT", saved)
    eventually(lambda: source()["lastSuccessAt"] is not None)
    assert "EURUSD" in api.request(scope)["symbols"]
    toggle = "/admin/sources/103?mode=live"
    api.request(toggle, "PUT", dict(source(), active=False))
    paused = source()
    assert not paused["active"]
    for path in ("/mt5/positions", "/mt5/positions/csv", "/mt5/dealer/positions",
                 "/mt5/country-analysis/options", "/reports/hub-balance/options",
                 "/reports/products/103/directory", "/rules/scope-options?source=103"):
        result = api.request(path + ("&" if "?" in path else "?") + "mode=live", expected=503)
        assert b"SNAPSHOT_DISABLED" in result, (path, result)
    time.sleep(1.2)  # More than two scheduled polls.
    assert source()["lastSuccessAt"] == paused["lastSuccessAt"]
    mysql("INSERT INTO snapshot.mt5_symbols VALUES ('SCOPE_QA',0.01,'EUR','USD')")
    api.request(toggle, "PUT", dict(paused, active=True))
    assert "SCOPE_QA" in api.request(scope)["symbols"]
    mysql("DELETE FROM snapshot.mt5_symbols WHERE Symbol='SCOPE_QA'")
    eventually(lambda: source()["lastSuccessAt"] != paused["lastSuccessAt"])
    print("Passed: hot setup, schema rollback, redaction, credential changes, revision conflicts, pause and resume")


def verify_mixed_valuation(api, mysql):
    mysql("""
        USE snapshot;
        INSERT INTO mt5_deals_2026 VALUES
          (901,901,7,'RATEQA',1,1,0,1.1,100000000,100000000,10,0,0,0,'2026-01-15 12:01:00',100000,1,1,0,0),
          (902,902,7,'RATEQA',1,1,0,1.1,100000000,100000000,15,0,0,0,'2026-01-15 12:02:00',100000,0,1,0,0);
    """)
    fills = api.request("/mt5/dealer/fills?mode=live&from=2026-01-15&to=2026-01-15&login=7")
    row = next(r for r in fills if r["symbol"] == "RATEQA")
    # BIGINT columns such as COUNT(*) are returned as strings to preserve ticket precision.
    assert int(row["trades"]) == int(row["executions"]) == 2 and row["pnlUsd"] == -25, row
    assert row["closedLots"] == 2 and row["closedVolumeUsd"] is None and row["tradeVolumeUsd"] is None, row
    print("Passed: mixed valid and missing conversion rates suppress only affected USD volume totals")


def verify_live_reports(api):
    date = "2026-01-06"
    validated = check_live(api, date)
    dates = "?mode=live&from=" + date + "&to=" + date
    for target in (
        "/mt5/dealer/cash" + dates,
        "/mt5/dealer/gateway-fills" + dates,
        "/mt5/dealer/reconciliation" + dates,
        "/mt5/dealer/eod?mode=live",
        "/mt5/dealer/closed-report?mode=live&fromAt=2026-01-06T00:00&toAt=2026-01-06T23:59&lookbackDays=30",
        "/mt5/dealer/search?mode=live&term=7",
        "/mt5/country-analysis/options?mode=live",
        "/mt5/country-analysis/facts" + dates,
    ):
        assert isinstance(api.request(target), (list, dict)), target
    print(f"Passed: {len(validated)} Live report and CSV variants, dealer and country queries")
    return validated


def seed_routes(api):
    assert not api.request("/routing-rules?mode=live")
    for priority, pattern in enumerate(["QA-A", "QA-B", "QA-C", "QA-D", "QA-E", "*"]):
        api.request("/routing-rules?mode=demo", "POST",
                    dict(priority=priority, groupPattern=pattern, enabled=True,
                         fractionA=1 if pattern == "QA-A" else 0))
    return api.request("/routing-rules?mode=demo")


def verify_routes(api, originals):
    rows = api.request("/routing-rules?mode=live")
    assert len(rows) == 6
    assert [r["rule"] for r in rows] == [r["rule"] for r in originals]
    assert api.request("/routing-rules?mode=demo") == originals
    for group, index, fraction in (("QA-A", 0, 1), ("QA-B", 1, 0), ("other", 5, 0)):
        preview = api.request("/routing-rules/preview?mode=live&group=" + group)
        assert not preview["viaDefault"] and preview["fraction"] == fraction
        assert preview["matchedRuleId"] == rows[index]["id"]
    return rows


def verify_late_history(mysql):
    def scalar(statement):
        return mysql("USE risk_test; " + statement).stdout.strip()

    cursor = "SELECT deal_cursor->>'$.mt5_deals_2026' FROM risk_source WHERE id=103"
    eventually(lambda: int(scalar(cursor)) >= 1201)
    before = scalar(cursor)
    # Synthetic late rows only. Test both directions of a partial historical reversal.
    query = ("SELECT GROUP_CONCAT(event_id ORDER BY event_id) FROM live_observation "
             "WHERE source_id=103 AND event_id REGEXP '^deal:4[0-4](:in)?$'")
    assert scalar(query) == "NULL"
    mysql("""USE snapshot;
        INSERT INTO mt5_deals_2026
        SELECT n,n,Login,Symbol,Action,IF(n=40,0,2),Reason,Price,
               IF(n=44,0,300000000),IF(n IN (42,43),100000000,0),0,0,0,0,
               '2026-01-07 12:01:00',ContractSize,1,0,0,0
        FROM mt5_deals_2026 CROSS JOIN
             (SELECT 40 n UNION ALL SELECT 41 UNION ALL SELECT 42 UNION ALL SELECT 43 UNION ALL SELECT 44) cases_
        WHERE Deal=10""")
    expected = "deal:40,deal:41:in,deal:42,deal:42:in,deal:43,deal:43:in"
    eventually(lambda: scalar(query) == expected)
    mysql("""USE risk_test; DELETE FROM live_observation
             WHERE source_id=103 AND event_id IN ('deal:42:in','deal:43')""")
    eventually(lambda: scalar(query) == expected)
    scan = "SELECT scan_version FROM mt5_history_cursor WHERE partition_name='mt5_deals_2026'"
    version = int(scalar(scan))
    eventually(lambda: int(scalar(scan)) > version)
    assert scalar(query) == expected and scalar(cursor) == before
    print("Passed: late ticket, partial reversals, opening-only and zero volume without cursor rewind")


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-observations", type=Path)
    parser.add_argument("--ui", action="store_true", help="Exercise the built frontend with Playwright")
    parser.add_argument("--reader", action="store_true",
                        help="Run the Python connector with a simulated SDK, using its Python environment")
    options = parser.parse_args()
    observations = set()
    if options.api_observations:
        options.api_observations.unlink(missing_ok=True)

    def observe(method, target, status):
        observations.add((method, target.split("?", 1)[0], status))

    name = "lex-snapshot-test-" + secrets.token_hex(4)
    password = secrets.token_urlsafe()
    env = dict(os.environ, MYSQL_ROOT_PASSWORD=password)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "-p",
            "127.0.0.1::3306",
            "-e",
            "MYSQL_ROOT_PASSWORD",
            "mysql:8.0",
        ],
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    java = None
    try:

        def mysql(sql, required=True):
            result = subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    name,
                    "sh",
                    "-c",
                    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --protocol=TCP -h127.0.0.1 -uroot -N -B',
                ],
                input="SET SESSION lock_wait_timeout=25;\n" + sql,
                text=True,
                capture_output=True,
                timeout=75,
            )
            if required and result.returncode:
                raise AssertionError(result.stderr.strip())
            return result

        def mysql_ready():
            # The initialization server has no TCP listener. Wait for a real query.
            return mysql("SELECT 1", False).returncode == 0

        print("Waiting for the disposable MySQL TCP listener", flush=True)
        eventually(mysql_ready, timeout=360)
        print("MySQL ready, loading the isolated MT5 and risk schemas", flush=True)
        mysql((ROOT / "tests/mt5_snapshot_fixture.sql").read_text())
        db_port = (
            subprocess.check_output(["docker", "port", name, "3306/tcp"], text=True)
            .strip()
            .split(":")[-1]
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            api_port = probe.getsockname()[1]
        base = "http://127.0.0.1:" + str(api_port)
        jdbc = "jdbc:mysql://127.0.0.1:" + db_port + "/"
        # Explicit test environment keeps ambient developer credentials and other adapters out of the fixture.
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("LEX_", "SPRING_"))
        }
        env.update(
            SERVER_ADDRESS="127.0.0.1",
            SPRING_LIFECYCLE_TIMEOUT_PER_SHUTDOWN_PHASE="5s",
            LEX_API_PORT=str(api_port),
            LEX_ADMIN_PASSWORD=password,
            LEX_SECRET_KEY=base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
            LEX_COOKIE_SECURE="false",
            LEX_JDBC_URL=jdbc + "risk_test?connectionTimeZone=UTC",
            LEX_DB_USER="risk_test",
            LEX_DB_PASSWORD="fixture_writer",
            LEX_POLL_MS="500",
        )
        from_environment = os.environ.get("LEX_TEST_SNAPSHOT_ENV") == "1"
        if from_environment:
            env.update(
                LEX_MT5_SNAPSHOT_JDBC_URL=jdbc + "snapshot",
                LEX_MT5_SNAPSHOT_USER="snapshot_reader",
                LEX_MT5_SNAPSHOT_PASSWORD="fixture_reader",
                LEX_MT5_SERVER_ZONE="Europe/Helsinki",
            )

        opener = build_opener(ProxyHandler({}))

        def ready():
            if java.poll() is not None:
                raise AssertionError(f"Snapshot fixture API exited during startup ({java.returncode})")
            try:
                with opener.open(base + "/api/health/ready", timeout=2) as response:
                    return response.status == 200
            except (URLError, TimeoutError, socket.timeout):
                return False

        with tempfile.TemporaryFile() as log:

            def start():
                return subprocess.Popen(
                    ["java", "-jar", str(ROOT / "backend/target/lex-risk-1.0.0.jar")],
                    env=env,
                    stdout=log,
                    stderr=log,
                )

            java = start()
            eventually(ready, timeout=180)
            api = Browser(base, observe=observe)
            api.login("admin", password)

            live_sources = api.request("/sources?mode=live")
            assert [s["id"] for s in live_sources if s["intake"] == "managed"] == [103]
            for retired in (101, 102):
                api.request(f"/sources/{retired}/events?mode=live", "POST", [], expected=404)

            def source():
                return next(
                    s for s in api.request("/sources?mode=live") if s["id"] == 103
                )

            def alerts():
                return api.request("/alerts?mode=live")["total"]

            if not from_environment:
                originals = seed_routes(api)
                configure_snapshot(api, jdbc, mysql, source)
                live_routes = verify_routes(api, originals)
            eventually(lambda: source()["lastSuccessAt"] is not None)
            assert source()["sourceAsOf"].startswith("2026-01-05T10:00:30")
            assert api.request("/mt5/positions?mode=live")["total"] == 1
            limits = "/exposure-limits?mode=live"
            edit_limit = "/exposure-limits/EURUSD?mode=live"
            limit = api.request(limits)[0]
            assert limit["core"] == "EURUSD" and limit["netUsd"] == 106000
            assert limit["status"] == "unset" and limit["limitUsd"] is None
            change = dict(revision=0, limitUsd=106000)
            api.request(edit_limit, "PUT", change)
            api.request(edit_limit, "PUT", change, expected=409)
            checked = api.request(limits)[0]
            assert checked["status"] == "breach" and checked["utilisationPct"] == 100
            assert api.request("/exposure-limits?mode=demo") == []
            api.request(edit_limit, "PUT", dict(revision=1, limitUsd=None))
            assert api.request(limits)[0]["status"] == "unset"
            print("Passed: Live exposure, no implicit limit, threshold equality, conflict, reset and isolation")
            api.request("/mt5/positions?mode=demo", expected=404)
            api.request("/sources/103/events?mode=live", "POST", [], expected=405)
            api.request("/sources/103/snapshot?mode=demo", expected=404)
            api.request("/reports?mode=live", expected=404)
            schema = next(s for s in api.request("/rules/schemas") if s["type"] == 1)
            rule = dict(
                type=1,
                name="Fixture lots",
                enabled=True,
                priority="high",
                dataSourceId=103,
                params={f["key"]: f["default"] for f in schema["fields"]},
                **schema["throttle"],
            )
            api.request("/rules?mode=demo", "POST", rule, expected=404)
            rule["params"]["lotThreshold"] = 1
            api.request("/rules?mode=live", "POST", rule)
            assert not api.request("/rules?mode=demo")
            assert alerts() == 0
            # Break the upstream read after a good baseline. The committed inventory and cursor must survive.
            mysql("RENAME TABLE snapshot.mt5_symbols TO snapshot.hidden_symbols")
            eventually(lambda: source()["lastError"] is not None)
            assert api.request("/sources/103/snapshot?mode=live")["total"] == 2
            mysql(
                "USE snapshot; RENAME TABLE hidden_symbols TO mt5_symbols;"
                "INSERT INTO mt5_deals_2026 SELECT 11,9,Login,Symbol,Action,Entry,Reason,Price,300000000,"
                "0,0,0,0,0,'2026-01-05 12:01:00',ContractSize,1,0,0,0 FROM mt5_deals_2026 WHERE Deal=10;"
            )
            eventually(lambda: alerts() == 1)
            from markout_smoke import verify as verify_markout

            verify_markout(api)
            assert api.request("/alerts?mode=demo")["total"] == 0
            alert = api.request("/alerts?mode=live")["rows"][0]
            api.request(f"/alerts/{alert['id']}?mode=demo", expected=404)
            api.request(
                f"/alerts/{alert['id']}?mode=demo",
                "PUT",
                dict(status="ignored", revision=1),
                expected=409,
            )
            assert api.request("/mt5/deals?mode=live")["total"] == 2
            assert (
                api.request("/mt5/deals?mode=live&from=2026-01-05&to=2026-01-05")[
                    "total"
                ]
                == 2
            )
            assert api.request("/mt5/deals?mode=live&to=2026-01-04")["total"] == 0
            api.request(
                "/mt5/deals?mode=live&from=2026-01-05&to=2026-01-04", expected=400
            )
            assert (
                len(
                    api.request(
                        "/mt5/deals/csv?mode=live&from=2026-01-05&to=2026-01-05"
                    )
                )
                == 3
            )
            # An idle pooled reader must not retain a transaction after a streamed CSV export.
            # Make this deterministic even when the next poll would eventually reuse that reader.
            idle = mysql("""
                SELECT COUNT(*) FROM information_schema.innodb_trx t
                JOIN information_schema.processlist p ON p.id=t.trx_mysql_thread_id
                WHERE p.user='snapshot_reader' AND p.command='Sleep'
                  AND t.trx_started < NOW() - INTERVAL 2 SECOND
            """)
            assert idle.stdout.strip() == "0", "Snapshot reader left a transaction open"
            mysql(
                "USE snapshot; INSERT INTO mt5_deals_2026 SELECT 12,PositionID,Login,Symbol,1,1,Reason,Price,1000000,"
                "VolumeExt,50,-3,-2,-1,'2026-01-06 00:00:00',ContractSize,1,0,0,0 FROM mt5_deals_2026 WHERE Deal=10"
            )
            assert api.request("/mt5/company-pnl?mode=live&to=2026-01-05")["total"] == 0
            company = api.request("/mt5/company-pnl?mode=live&from=2026-01-06")["rows"][
                0
            ]
            assert company["companyClosedPnl"] == -44 and company["currency"] == "USD"
            java.terminate()
            java.wait(timeout=20)
            mysql(
                "USE risk_test; UPDATE console_policy SET timezone='Asia/Shanghai',revision=9 WHERE data_mode='DEMO';"
                "UPDATE risk_source SET name='Existing MT5 snapshot' WHERE id=103;"
                "INSERT INTO flyway_schema_history(installed_rank,version,description,type,script,installed_by,execution_time,success) "
                "VALUES(1,'34','Existing database','SQL','V34__existing.sql','fixture',0,1)"
            )
            configure_native(env)
            java = start()
            eventually(ready, timeout=180)
            print("Snapshot API ready", flush=True)
            api.login("admin", password)
            verify_native(api, eventually)
            assert api.request("/admin/policy")["timezone"] == "Asia/Shanghai"
            assert source()["name"] == "Existing MT5 snapshot"
            assert mysql("SELECT version FROM risk_test.flyway_schema_history").stdout.strip() == "34"
            before = source()["lastSuccessAt"]
            eventually(lambda: source()["lastSuccessAt"] != before)
            assert alerts() == 1
            # All account groups with no matching routing rule default to B at report time.
            mysql("USE snapshot; INSERT INTO mt5_deals_2026(Deal,Login,Action,Profit,TimeMsc) "
                  "VALUES(99,7,2,25,'2026-01-06 13:00:00')")
            balance = "/reports/hub-balance/"
            query = "?mode=live&login=7&fromAt=2026-01-06T13:00&toAt=2026-01-06T13:01&serverClock=true"
            if not from_environment:
                assert verify_routes(api, originals) == live_routes
                assert api.request(balance + "rows" + query + "&book=unruled")["total"] == 0
                catch = live_routes[-1]
                edit = f"/routing-rules/{catch['id']}?mode=live&revision="
                api.request(edit + "1", "PUT", dict(catch["rule"], enabled=False))
                assert api.request("/routing-rules/preview?mode=live&group=real")["viaDefault"]
            for book in ["b", "unruled"]:
                scoped = query + "&book=" + book
                assert api.request(balance + "rows" + scoped)["total"] == 1
                assert api.request(balance + "totals" + scoped)[0]["amountUsd"] == 25
                assert len(api.request(balance + "rows/csv" + scoped + "&layout=console")) == 2
            assert api.request(balance + "rows" + query + "&book=a")["total"] == 0
            if not from_environment:
                api.request(edit + "2", "PUT", catch["rule"])
                current_routes = verify_routes(api, originals)
            verify_linked_and_dormant(api, mysql)
            verify_dealer_reports(api)
            verify_daily_position_report(api, mysql)
            live_reports = verify_live_reports(api)
            verify_mixed_valuation(api, mysql)
            verify_late_history(mysql)
            saved = api.request("/reports/hub-abadmin/local-snapshots?mode=live")
            verify_manager(api, eventually, password if options.ui else None)
            if not from_environment:
                assert verify_routes(api, originals) == current_routes
                assert api.request("/reports/hub-abadmin/local-snapshots?mode=live") == saved
                print("Passed: A/B, catch-all vs default, restart, second source and attribution history")
            if options.reader:
                from reader_contract import verify_reader
                verify_reader(api, mysql, eventually)
            print(
                "Passed: SELECT-only MT5, UTC conversion, baseline, incremental rule alert, failure rollback, restart deduplication and mode isolation"
            )
    finally:
        if java and java.poll() is None:
            java.terminate()
            try:
                java.wait(timeout=45)
            except subprocess.TimeoutExpired:
                java.kill()
                java.wait()
        subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)
    if options.api_observations:
        inventory = json.loads(MAPPINGS.read_text())
        receipt = dict(observations=match_requests(inventory, observations), liveReportVariants=live_reports)
        options.api_observations.write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    run()
