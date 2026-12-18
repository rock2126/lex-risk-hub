"""Build and exercise the rewrite against a newly-created, isolated MySQL volume."""

import argparse
import base64
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--portable",
        action="store_true",
        help="Run distributed Demo checks without the private capture archive",
    )
    mode.add_argument("--full", action="store_true",
                      help="Require the private capture archive for parity checks")
    parser.add_argument(
        "--replay-live",
        type=Path,
        metavar="RECEIPT",
        help="Replay local Live fills inside this disposable database and save aggregate results",
    )
    parser.add_argument(
        "--api-observations",
        type=Path,
        help="Save registered routes and statuses observed in this disposable stack",
    )
    options = parser.parse_args()
    if options.api_observations:
        import json

        sys.path.insert(0, str(ROOT / "tests"))
        from api_coverage import gateway_coverage, MAPPINGS

        if not MAPPINGS.is_file():
            raise SystemExit(
                "Run mvn -f backend/pom.xml test to produce Spring's route inventory"
            )
        inventory = json.loads(MAPPINGS.read_text())
        options.api_observations.unlink(missing_ok=True)
    portable = options.portable or (not options.full and not (ROOT / "data/risk-fixtures").is_dir())
    print("Fixture checks: " + ("distributed Demo bundle" if portable else "private parity archive"), flush=True)
    fixtures = ROOT / ("fixtures/bundle" if portable else "data/risk-fixtures")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("LEX_", "COMPOSE_"))
    }
    env.update(
        LEX_SECRET_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
        LEX_ADMIN_PASSWORD=secrets.token_urlsafe(32),
        LEX_VIEWER_PASSWORD=secrets.token_urlsafe(32),
        LEX_DB_PASSWORD=secrets.token_urlsafe(32),
        LEX_DB_ROOT_PASSWORD=secrets.token_urlsafe(32),
        LEX_COOKIE_SECURE="false",
        LEX_WEB_PORT="0",
        LEX_FIXTURE_DIR=str(fixtures),
        LEX_DEMO_FILE="/fixtures/demo.ndjson.gz",
    )
    if os.environ.get("LEX_ROUTE_CAPTURE_DIR"):
        env["LEX_ROUTE_CAPTURE_DIR"] = os.environ["LEX_ROUTE_CAPTURE_DIR"]
    for name in ("demo.ndjson.gz", "demo-scopes.ndjson.gz", "demo-details.ndjson.gz", "demo-account-alerts.ndjson.gz"):
        if not (fixtures / name).is_file():
            raise SystemExit("Missing demo fixture: " + name)
    project = "lex-test-" + secrets.token_hex(6)
    env.update(LEX_API_IMAGE=project + "-api", LEX_WEB_IMAGE=project + "-web")
    compose = ["docker", "compose", "--env-file", os.devnull, "--project-name", project]

    def execute(command):
        subprocess.run(command, cwd=ROOT, env=env, check=True)

    execute(["node", "tests/dealer_values.mjs"])
    try:
        execute(compose + ["up", "-d", "--build"])
        address = subprocess.check_output(
            compose + ["port", "web", "8080"], cwd=ROOT, env=env, text=True
        ).strip()
        base = "http://" + address
        opener = build_opener(ProxyHandler({}))
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                with opener.open(base + "/api/health/ready", timeout=2) as res:
                    if res.status == 200:
                        break
            except (OSError, URLError):
                pass
            time.sleep(1)
        else:
            raise RuntimeError("Demo seed did not become ready within 180 seconds")
        for filename in ("http_smoke.py", "auth_smoke.py", "company_access_smoke.py"):
            execute([sys.executable, "tests/" + filename, base])
        execute([sys.executable, "tests/symbol_categories_smoke.py", base, project])
        execute(
            [sys.executable, "tests/report_parity.py", base]
            + (["--portable"] if portable else [])
        )
        execute(
            [sys.executable, "tests/alerts_admin_smoke.py", base]
            + (["--portable"] if portable else [])
        )
        execute([sys.executable, "tests/retention_smoke.py", base, project])
        if options.replay_live:
            execute(
                [
                    sys.executable,
                    "tests/live_rule_replay.py",
                    base,
                    project,
                    str(options.replay_live.resolve()),
                ]
            )
        execute([sys.executable, "tests/notification_smoke.py", base, project])
        execute([sys.executable, "tests/report_extensions.py", base])
        execute([sys.executable, "tests/event_api_smoke.py", base])
        execute(["node", "tests/brand_ui.mjs", base])
        execute(["node", "tests/console_ui.mjs", base])
        execute(["node", "tests/chunk_ui.mjs", base])
        execute(["node", "tests/overview_ui.mjs", base])
        execute(["node", "tests/responsive_ui.mjs", base])
        execute(["node", "tests/prototype_ui.mjs", base, "--test-alert-decisions"])
        execute(["node", "tests/management_ui.mjs", base])
        execute(["node", "tests/rule_forms_ui.mjs", base])
        execute(["node", "tests/menu_access_ui.mjs", base])
        execute(["node", "tests/alert_toast_ui.mjs", base])
        if options.api_observations:
            observations = gateway_coverage(compose, inventory, env=env)
    finally:
        try:
            execute(compose + ["down", "--volumes"])
        finally:
            subprocess.run(["docker", "image", "rm", env["LEX_API_IMAGE"], env["LEX_WEB_IMAGE"]],
                           cwd=ROOT, env=env, check=False, stdout=subprocess.DEVNULL)
    if options.api_observations:
        options.api_observations.write_text(json.dumps(observations, indent=2) + "\n")


if __name__ == "__main__":
    run()
