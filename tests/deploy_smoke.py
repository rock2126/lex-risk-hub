"""Install twice from portable source and Demo bundles, with no workstation data or prototype."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from time import monotonic, sleep
import hashlib
import os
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
    options = parser.parse_args()
    environment = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("LEX_", "FINCTRA_", "COMPOSE_"))
    }
    environment.update(
        COMPOSE_PROJECT_NAME="finctra-install-" + secrets.token_hex(6),
        FINCTRA_WEB_PORT="0",
    )
    with tempfile.TemporaryDirectory(prefix="finctra-install-") as directory:
        bundle = Path(directory) / "lex-risk.tar.gz"
        subprocess.run(
            [sys.executable, str(ROOT / "tools/package_release.py"), str(bundle)],
            check=True,
        )
        with tarfile.open(bundle) as archive:
            for entry in archive:
                name = Path(entry.name)
                assert (
                    name.parts[0] == "lex-risk"
                    and ".." not in name.parts
                    and entry.isfile()
                )
                assert not set(name.parts) & {
                    "data",
                    "reference",
                    "node_modules",
                    "target",
                    "dist",
                }
                archive.extract(entry, directory)
        app = Path(directory) / "lex-risk"
        args = dict(cwd=app, env=environment)
        creds = app / "data/risk-demo.env"
        compose = ["docker", "compose", "--env-file", str(creds)]
        try:
            subprocess.run(["make", "deploy"], check=True, **args)
            assert (
                not (app / "reference").exists()
                and not (app / "data/live.env").exists()
            )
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
            subprocess.run(
                ["docker", "stop", original],
                check=True,
                stdout=subprocess.DEVNULL,
                **args,
            )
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
                sessionSurvivedApiLoss=True,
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


if __name__ == "__main__":
    verify()
