"""Run MT5 cursor, rollback and workspace-isolation checks against a disposable MySQL instance."""

import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

from http_smoke import Browser

ROOT = Path(__file__).resolve().parents[1]


def eventually(check, timeout=55):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.3)
    raise AssertionError("Timed out waiting for " + check.__name__)


def run():
    name = "finctra-snapshot-test-" + secrets.token_hex(4)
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
                input=sql,
                text=True,
                capture_output=True,
            )
            if required and result.returncode:
                raise AssertionError(result.stderr.strip())
            return result

        eventually(lambda: mysql("SELECT 1", False).returncode == 0)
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
            if not k.startswith(("LEX_", "FINCTRA_", "SPRING_"))
        }
        env.update(
            SERVER_ADDRESS="127.0.0.1",
            FINCTRA_API_PORT=str(api_port),
            FINCTRA_ADMIN_PASSWORD=password,
            FINCTRA_COOKIE_SECURE="false",
            FINCTRA_JDBC_URL=jdbc + "risk_test?connectionTimeZone=UTC",
            FINCTRA_DB_USER="risk_test",
            FINCTRA_DB_PASSWORD="fixture_writer",
            FINCTRA_MT5_SNAPSHOT_JDBC_URL=jdbc + "snapshot",
            FINCTRA_MT5_SNAPSHOT_USER="snapshot_reader",
            FINCTRA_MT5_SNAPSHOT_PASSWORD="fixture_reader",
            FINCTRA_MT5_SERVER_ZONE="Europe/Helsinki",
            FINCTRA_POLL_MS="500",
        )

        def ready():
            try:
                with urlopen(base + "/api/health/ready", timeout=2) as response:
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
            eventually(ready)
            api = Browser(base)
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

            eventually(lambda: source()["lastSuccessAt"] is not None)
            assert source()["sourceAsOf"].startswith("2026-01-05T10:00:30")
            assert api.request("/mt5/positions?mode=live")["total"] == 1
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
            java = start()
            eventually(ready)
            api.login("admin", password)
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
            for book in ["b", "unruled"]:
                scoped = query + "&book=" + book
                assert api.request(balance + "rows" + scoped)["total"] == 1
                assert api.request(balance + "totals" + scoped)[0]["amountUsd"] == 25
                assert len(api.request(balance + "rows/csv" + scoped + "&layout=console")) == 2
            assert api.request(balance + "rows" + query + "&book=a")["total"] == 0
            print(
                "Passed: SELECT-only MT5, UTC conversion, baseline, incremental rule alert, failure rollback, restart deduplication and mode isolation"
            )
    finally:
        if java and java.poll() is None:
            java.terminate()
            java.wait(timeout=20)
        subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    run()
