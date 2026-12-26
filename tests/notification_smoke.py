"""Deliver a real rule alert to a private SMTP sink on the current test network."""

import json
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from http_smoke import Browser, setting


def wait_for_sink(host, timeout=20):
    # docker run -d returns before Python has bound the socket. Check the banner over
    # the private Docker network, without retrying the application endpoint or delivery.
    probe = """
import socket, sys
with socket.create_connection((sys.argv[1], 2525), timeout=2) as conn:
    if not conn.makefile("rb").readline().startswith(b"220 "):
        sys.exit("Missing SMTP greeting")
    conn.sendall(b"QUIT\\r\\n")
"""
    deadline = time.monotonic() + timeout
    while True:
        result = subprocess.run(
            ["docker", "exec", host, "python", "-B", "-c", probe, host],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return
        if time.monotonic() >= deadline:
            raise AssertionError("Private SMTP sink did not become ready: " + result.stderr)
        time.sleep(0.25)


def run(base, project):
    if not re.fullmatch(r"lex-test-[0-9a-f]{12}", project):
        raise ValueError("Disposable Compose project required")
    host = project + "-smtp"
    script = Path(__file__).parent.resolve() / "fixtures/smtp_sink.py"
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-d",
            "--name",
            host,
            "--network",
            project + "_default",
            "--mount",
            f"type=bind,source={script},target=/sink.py,readonly",
            "python:3.11-alpine",
            "python",
            "-B",
            "/sink.py",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    try:
        wait_for_sink(host)
        exercise(base, host)
    finally:
        subprocess.run(["docker", "stop", host], check=True, stdout=subprocess.DEVNULL)


def exercise(base, host):
    api = Browser(base)
    api.login("admin", setting("ADMIN_PASSWORD"))
    viewer = Browser(base)
    viewer.login("viewer", setting("VIEWER_PASSWORD"))
    root = "/admin/channels"
    reader = "/admin/mail-services"
    channels = api.request(root)
    assert len(channels) == 6 and not any(c["enabled"] for c in channels)
    viewer.request(root, expected=403)
    api.request(
        reader,
        "POST",
        dict(
            name="Local sink",
            host=host,
            port=2525,
            useTls=False,
            user="",
            verifiedSenders=["console@example.test"],
            assignedCompanyIds=[],
            revision=0,
        ),
    )
    service = next(s for s in api.request(reader) if s["name"] == "Local sink")
    api.request(reader + "/" + str(service["id"]) + "/test", "POST")
    email = dict(
        enabled=True,
        smtpId=service["id"],
        sender="console@example.test",
        recipient="risk@example.test",
        revision=0,
    )
    api.request(
        root + "/email", "PUT", dict(email, sender="wrong@example.test"), expected=400
    )
    api.request(root + "/email", "PUT", email)
    api.request(root + "/email", "PUT", email, expected=409)
    assert not any(c["enabled"] for c in api.request(root + "?mode=live"))
    api.request(
        reader + "/" + str(service["id"]) + "?revision=1", "DELETE", expected=409
    )
    # Only the private SMTP channel is enabled. Store a disabled HTTP configuration to test redaction.
    token = secrets.token_urlsafe(20)
    api.request(
        root + "/http",
        "PUT",
        dict(
            enabled=False,
            revision=0,
            destination="https://example.test/test",
            credential=token,
        ),
    )
    safe = next(c for c in api.request(root) if c["channel"] == "http")
    assert (
        safe["hasDestination"]
        and safe["hasCredential"]
        and token not in json.dumps(safe)
    )
    api.request(
        root + "/http",
        "PUT",
        dict(enabled=False, revision=1, destination="https://example.test/other"),
        expected=400,
    )
    login = "99999829"
    schema = next(s for s in api.request("/rules/schemas") if s["type"] == 1)
    rule = dict(
        type=1,
        name="Delivery test",
        enabled=True,
        priority="high",
        dataSourceId=2,
        params={f["key"]: f["default"] for f in schema["fields"]},
        scopeLogins=[login],
        **schema["throttle"],
    )
    api.request("/rules", "POST", rule)
    event = dict(
        eventId="delivery-" + secrets.token_hex(6),
        kind="open",
        timeUtc=datetime.now(timezone.utc).isoformat(),
        login=login,
        symbol="XAUUSD",
        side="buy",
        lots=3,
        currency="USD",
        ticket="delivery-ticket",
    )
    result = api.request("/sources/2/events", "POST", [event])
    assert (
        result["alerts"] >= 1
        and api.request("/sources/2/events", "POST", [event])["alerts"] == 0
    )
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        deliveries = api.request(root + "/deliveries")
        if len(deliveries) == result["alerts"] and all(
            r["state"] == "sent" for r in deliveries
        ):
            break
        time.sleep(0.5)
    else:
        raise AssertionError(("Delivery timeout", deliveries))
    messages = [
        json.loads(line)
        for line in subprocess.check_output(
            ["docker", "exec", host, "cat", "/tmp/received"], text=True
        ).splitlines()
    ]
    assert len(messages) == len(deliveries)
    for sender, recipients, subject in messages:
        assert (
            sender == email["sender"]
            and recipients == [email["recipient"]]
            and subject.startswith("LEX DEMO #")
        )
    assert api.request(root + "/deliveries?mode=live") == []
    print(
        "Passed: SMTP handshake, delivery to an isolated receiver, alert replay deduplication, channel redaction, sender validation and mode isolation"
    )


if __name__ == "__main__":
    run(*sys.argv[1:])
