"""Start or upgrade the local Compose deployment without depending on the prototype."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BUNDLE = ROOT / "fixtures/bundle"
PASSWORDS = (
    "LEX_DB_ROOT_PASSWORD",
    "LEX_DB_PASSWORD",
    "LEX_ADMIN_PASSWORD",
)


def dotenv(name, value):
    if "\n" in value or "\r" in value or "\0" in value:
        raise ValueError(f"{name} must be a single-line setting")
    return name + "='" + value.replace("\\", "\\\\").replace("'", "\\'") + "'\n"


def ensure_credentials(path):
    # Write the complete file atomically. A power loss cannot leave a partial set of DB credentials.
    previous = path.read_text() if path.exists() else ""
    names = {
        line.split("=", 1)[0].strip() for line in previous.splitlines() if "=" in line
    }
    defaults = {name: secrets.token_urlsafe(32) for name in PASSWORDS}
    defaults.update(
        LEX_SECRET_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
        LEX_COOKIE_SECURE="false",
        LEX_DEMO_FILE="/fixtures/demo.ndjson.gz",
    )
    # Retain the original named volume, schema, DB login and session cookie during an upgrade.
    if "FINCTRA_DB_PASSWORD" in names and "COMPOSE_PROJECT_NAME" not in names:
        defaults.update(
            COMPOSE_PROJECT_NAME="finctra-risk",
            LEX_MYSQL_DATABASE="finctra",
            LEX_MYSQL_USER="finctra",
            LEX_SESSION_COOKIE="FINCTRA_RISK_SESSION",
        )
    additions = ""
    for name, default in defaults.items():
        legacy = name.replace("LEX_", "FINCTRA_", 1)
        if name not in names and legacy not in names:
            value = os.environ.get(name, os.environ.get(legacy, default))
            additions += dotenv(name, value)
    if additions:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
            try:
                temp.write(
                    previous.rstrip("\n") + "\n" + additions if previous else additions
                )
                temp.flush()
                os.fsync(temp.fileno())
                os.replace(temp.name, path)
            finally:
                Path(temp.name).unlink(missing_ok=True)
    path.chmod(0o600)


def verify_bundle():
    expected = json.loads((BUNDLE / "sha256.json").read_text())
    files = ("demo.ndjson.gz", "demo-scopes.ndjson.gz", "demo-details.ndjson.gz", "demo-account-alerts.ndjson.gz")
    for name in files:
        path = BUNDLE / name
        if (
            not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != expected[name]
        ):
            raise SystemExit(f"Demo bundle checksum mismatch: {name}")


def web_origin(compose):
    binding = subprocess.check_output(
        [*compose, "port", "web", "8080"], text=True, cwd=ROOT
    ).splitlines()[0]
    host, port = binding.rsplit(":", 1)
    if host in ("0.0.0.0", "[::]"):
        host = "127.0.0.1"
    return f"http://{host}:{int(port)}"


def wait_for_web(origin):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            with opener.open(origin + "/api/health/ready", timeout=4) as response:
                ready = response.status == 200
            with opener.open(origin, timeout=4) as response:
                html = response.read(65536)
            if ready and b'id="root"' in html:
                return
        except (OSError, ValueError, URLError):
            pass
        time.sleep(1)
    raise SystemExit(
        f"Deployment readiness failed at {origin} (web page or API). MySQL volume is retained."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        type=Path,
        help="Override settings or supply read-only Live source connections",
    )
    args = parser.parse_args()
    extra = args.env_file.resolve() if args.env_file else DATA / "live.env"
    if args.env_file and not extra.is_file():
        parser.error("Deployment environment file does not exist")
    if not shutil.which("docker"):
        raise SystemExit("Install Docker Engine with Compose v2, then run make deploy")
    subprocess.run(["docker", "compose", "version"], check=True)
    verify_bundle()
    DATA.mkdir(exist_ok=True, mode=0o700)
    creds = DATA / "risk-demo.env"
    with (DATA / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ensure_credentials(creds)
        compose = ["docker", "compose", "--env-file", str(creds)]
        if extra.is_file():
            compose.extend(["--env-file", str(extra)])
        subprocess.run([*compose, "up", "--build", "-d"], cwd=ROOT, check=True)
        origin = web_origin(compose)
        wait_for_web(origin)
        print(f"LEX ready at {origin}\nLocal bootstrap credentials: {creds} (0600)")


if __name__ == "__main__":
    main()
