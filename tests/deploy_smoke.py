"""Install twice from portable source and Demo bundles, with no workstation data or prototype."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from time import monotonic, sleep
import hashlib
import os
import re
import secrets
import tarfile
import sys
import subprocess
import tempfile
from pathlib import Path
from http_smoke import Browser
from database_recovery import verify_restore

ROOT = Path(__file__).resolve().parents[1]


def verify():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--bundle", type=Path, help="Test a trusted local build without repackaging")
    options = parser.parse_args()
    environment = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("LEX_", "COMPOSE_"))
    }
    environment.update(
        COMPOSE_PROJECT_NAME="lex-install-" + secrets.token_hex(6),
        LEX_WEB_PORT="0",
    )
    project = environment["COMPOSE_PROJECT_NAME"]
    environment.update(LEX_API_IMAGE=project + "-api", LEX_WEB_IMAGE=project + "-web")
    with tempfile.TemporaryDirectory(prefix="lex-install-") as directory:
        bundle = options.bundle or (Path(directory) / "lex-risk.tar.gz")
        if not options.bundle:
            subprocess.run(
                [sys.executable, str(ROOT / "tools/package_release.py"), str(bundle)],
                check=True,
            )
        bundle_digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        with tarfile.open(bundle) as archive:
            for entry in archive:
                name = Path(entry.name)
                assert (
                    name.parts[0] == "lex-risk"
                    and ".." not in name.parts
                    and entry.isfile()
                    and entry.mtime > 0
                )
                assert not set(name.parts) & {
                    "data",
                    "reference",
                    "node_modules",
                    "target",
                    "dist",
                    ".env",
                }
                archive.extract(entry, directory)
        app = Path(directory) / "lex-risk"
        assert (app / "backend/python-mt5-connect/server/risk_reader.py").is_file()
        args = dict(cwd=app, env=environment)
        creds = app / ".env"
        compose = ["docker", "compose", "--env-file", str(creds)]
        try:
            subprocess.run(["make", "deploy"], check=True, **args)
            assert not (app / "reference").exists()
            assert creds.stat().st_mode & 0o077 == 0
            digest = hashlib.sha256(creds.read_bytes()).digest()

            def connect():
                address = subprocess.check_output(
                    compose + ["port", "web", "8080"], text=True, **args
                ).strip()
                client = Browser("http://" + address)
                values = {
                    k: v.strip("'")
                    for line in creds.read_text().splitlines()
                    if "=" in line
                    for k, v in [line.split("=", 1)]
                }
                client.login("admin", values["LEX_ADMIN_PASSWORD"])
                return client

            client = connect()
            assert client.request("/alerts")["total"] == 1964
            assert len(client.request("/rules/schemas")) == 34
            assert client.request("/alerts?mode=live")["total"] == 0
            # An editable seed role can be deleted or replaced by a restricted custom role.
            # Starting another API replica must never re-add the old permissions.
            for key in ("BOSS", "DEVELOPER"):
                client.request(f"/roles/{key}?revision=1", "DELETE")
            client.request("/roles", "POST", dict(
                key="DEVELOPER", label="Audit only", grants=["AUDIT_READ"], menus=["audit"]))
            policy = client.request("/admin/policy")
            client.request(
                "/admin/policy", "PUT", dict(policy, timezone="Asia/Shanghai")
            )
            subprocess.run(["make", "deploy"], check=True, **args)
            assert hashlib.sha256(creds.read_bytes()).digest() == digest
            assert connect().request("/admin/policy")["timezone"] == "Asia/Shanghai"
            original = subprocess.check_output(
                compose + ["ps", "-q", "api"], text=True, **args
            ).strip()
            client = connect()
            subprocess.run(
                compose + ["up", "-d", "--scale", "api=2", "--wait", "api"],
                check=True,
                **args,
            )
            # Docker health alone does not prove that the gateway discovered the new replica.
            # Check actual session reads before losing one instance.
            peers = set()
            discovery = monotonic()
            while len(peers) < 2:
                for _ in range(4):
                    assert client.request("/session")["name"] == "admin"
                logs = subprocess.check_output(
                    compose + ["logs", "--no-log-prefix", "--tail", "12", "web"],
                    text=True, **args,
                )
                peers = set(re.findall(
                    r'"GET /api/session HTTP/[\d.]+" 200 upstream=([\d.]+:4180) upstream_status=200',
                    logs,
                ))
                if len(peers) >= 2:
                    break
                assert monotonic() - discovery < 20, "Gateway did not route session reads to both replicas"
                sleep(0.25)
            discovery_seconds = monotonic() - discovery
            subprocess.run(
                ["docker", "stop", original],
                check=True,
                stdout=subprocess.DEVNULL,
                **args,
            )
            exit_code = int(subprocess.check_output(
                ["docker", "inspect", "-f", "{{.State.ExitCode}}", original],
                text=True, **args,
            ))
            assert exit_code in (0, 143), f"Unexpected API exit code {exit_code}"
            recovery = monotonic()
            gateway_failures = 0
            while True:
                try:
                    assert client.request("/session")["name"] == "admin"
                    break
                except AssertionError as exc:
                    if monotonic() - recovery > 20 or not any(
                        str(code) in str(exc) for code in (502, 503, 504)
                    ):
                        raise
                    gateway_failures += 1
                    sleep(0.25)
            recovery_seconds = monotonic() - recovery
            assert client.request("/alerts?size=1")["total"] == 1964
            roles = {row["key"]: row for row in client.request("/roles")}
            assert "BOSS" not in roles
            assert roles["DEVELOPER"]["grants"] == ["AUDIT_READ"]
            assert roles["DEVELOPER"]["menus"] == ["audit"]
            clients = [connect() for _ in range(8)]

            def sample(browser):
                durations = []
                for _ in range(12):
                    start = monotonic()
                    result = browser.request("/alerts?size=10")
                    assert result["total"] == 1964 and len(result["rows"]) == 10
                    durations.append((monotonic() - start) * 1000)
                return durations

            start = monotonic()
            with ThreadPoolExecutor(max_workers=len(clients)) as pool:
                samples = sorted(
                    value for batch in pool.map(sample, clients) for value in batch
                )
            elapsed = monotonic() - start
            receipt = dict(
                verifiedAt=datetime.now(timezone.utc).isoformat(),
                environment="isolated local Compose",
                bundleSha256=bundle_digest,
                stoppedApiExitCode=exit_code,
                verifiedApiReplicasBeforeLoss=len(peers),
                gatewayDiscoverySeconds=round(discovery_seconds, 3),
                sessionSurvivedApiLoss=True,
                roleChangesPreserved=True,
                recoverySeconds=round(recovery_seconds, 3),
                gatewayFailuresDuringRecovery=gateway_failures,
                activeApiReplicas=1,
                demoAlerts=1964,
                concurrency=len(clients),
                successfulReads=len(samples),
                elapsedSeconds=round(elapsed, 3),
                readsPerSecond=round(len(samples) / elapsed, 2),
                p95Milliseconds=round(samples[(95 * len(samples) + 99) // 100 - 1], 2),
            )
            source = subprocess.check_output(
                compose + ["ps", "-q", "db"], text=True, **args
            ).strip()
            receipt["mysqlRecovery"] = verify_restore(source)
            print(json.dumps(receipt))
            if options.receipt:
                options.receipt.write_text(json.dumps(receipt, indent=2) + "\n")
            print(
                "Passed: clean installation, seeded Demo, independent Live, web and API readiness, second deployment preserved credentials and MySQL data"
            )
        finally:
            if creds.is_file():
                subprocess.run(compose + ["down", "--volumes"], check=True, **args)
                subprocess.run(["docker", "image", "rm", environment["LEX_API_IMAGE"],
                                environment["LEX_WEB_IMAGE"]], check=False,
                               stdout=subprocess.DEVNULL, **args)


if __name__ == "__main__":
    verify()
