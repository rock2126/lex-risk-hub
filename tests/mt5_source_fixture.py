"""Exercise local-only Manager and native feed lifecycle without live credentials or writes."""

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import socket
import subprocess
from threading import Thread
import time
from urllib.parse import urlsplit

MANAGER = "/admin/sources/manager-api"
SERVER = "Local-Manager"
INFO = "/api/v1/monitoring/server-info"
SNAPSHOT = "/api/v1/query/source-snapshot"
EVENTS = "/api/v1/ws/events"


class ManagerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        token = self.headers.get("X-Internal-Token")
        if token not in self.server.tokens:
            self.send_error(401)
            return
        if token in self.path or "auth=" in self.path:
            self.send_error(400)
            return
        self.server.observed.add((path, token))
        if path == EVENTS:
            key = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
            accept = base64.b64encode(hashlib.sha1(key.encode("ascii")).digest())
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept.decode("ascii"))
            self.end_headers()
            self.close_connection = True
            self.connection.settimeout(120)
            try:
                for message in (b'{"type":"welcome"}', b'{"type":"event"}'):
                    self.wfile.write(bytes([0x81, len(message)]) + message)
                self.connection.recv(4096)
            except (ConnectionError, socket.timeout):
                pass
            return
        if path == INFO:
            result = dict(server_name=SERVER, server_address="127.0.0.1:443")
        elif path == SNAPSHOT:
            result = dict(
                server_name=SERVER,
                captured_at=int(time.time() * 1000),
                users=[dict(login="101", name="Test", group="real", country="Test")],
                accounts=[dict(login="101", balance=100, equity=105, profit=5, floating=0)],
                groups=[dict(group="real", currency="USD")],
                symbols=[dict(symbol="EURUSD", path="Forex\\EURUSD", point=0.00001,
                              digits=5, contract_size=100000, currency_base="EUR", currency_profit="USD")],
                positions=[dict(position="11", login="101", symbol="EURUSD", action="POSITION_BUY",
                                volume_ext="57000000", time_create=1796716800,
                                price_open=1.1, price_current=1.2, rate_profit=1)],
                orders=[dict(order="12", login="101", symbol="EURUSD", type="2",
                             volume_current_ext=1000000, price_order=1.05)],
                deals=[],
            )
            if self.server.incomplete:
                result["accounts"] = []
        else:
            self.send_error(404)
            return
        body = json.dumps(dict(ret_code=0, result=result)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def verify_manager(api, eventually, ui_password=None):
    with ThreadingHTTPServer(("127.0.0.1", 0), ManagerHandler) as server:
        original, rotated = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
        server.tokens = {original, rotated}
        server.observed = set()
        server.incomplete = False
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        endpoint = f"http://127.0.0.1:{server.server_port}"
        register = dict(endpoint=endpoint, token=original, serverZone="UTC")
        try:
            probe = MANAGER + "/test?mode=live"
            api.request(probe, "POST", dict(register, token="invalid"), expected=502)
            assert api.request(probe, "POST", register)["serverName"] == SERVER
            if ui_password:
                result = subprocess.check_output(
                    ["node", "tests/manager_source_ui.mjs", "--register"],
                    input=json.dumps(dict(base=api.base, username="admin", password=ui_password,
                                          endpoint=endpoint, token=original, serveDist=True)),
                    text=True, timeout=300,
                )
                browser = json.loads(result)
                source_id = browser["sourceId"]
                if api.observe:
                    for method, path, status in browser["observations"]:
                        api.observe(method, path, status)
                print("Passed: browser Manager test, identity, registration, streaming inventory and "
                      f"{browser['live']['pages']} Live screens ({browser['live']['endpoints']} API paths)")
            else:
                source_id = api.request(MANAGER + "?mode=live", "POST", register)["id"]
            api.request(MANAGER + "?mode=live", "POST", register, expected=409)
            path = f"{MANAGER}/{source_id}?mode=live"
            view = api.request(path)
            assert view["hasToken"] and "token" not in view and original not in json.dumps(view)

            def source():
                return next(s for s in api.request("/sources?mode=live") if s["id"] == source_id)

            def connected():
                row = source()
                return row["lastSuccessAt"] and not row["lastError"] and row["streamState"] == "STREAMING"

            eventually(connected)
            inventory = f"/sources/{source_id}/snapshot?mode=live"
            assert api.request(inventory)["total"] == 3
            directory = api.request(f"/reports/products/{source_id}/directory?mode=live")
            assert any(item["symbol"] == "EURUSD" for item in directory["products"])
            accounts = api.request(f"/reports/trading-accounts?mode=live&source={source_id}")
            assert accounts["total"] == 1 and accounts["rows"][0]["country"] == "Test"
            assert accounts["rows"][0]["floating"] == 0
            missing = api.request(f"/rules/source-requirements?mode=live&source={source_id}")
            assert set(map(int, missing)) == {6, 11, 12, 66, 69, 74, 79, 80}
            assert (EVENTS, original) in server.observed and (SNAPSHOT, original) in server.observed
            current = source()
            assert original not in json.dumps(current)
            update = dict(name=current["name"], active=True, revision=current["revision"],
                          endpoint=endpoint, serverZone="UTC")
            api.request(path, "PUT", dict(update, endpoint=endpoint + "/new"), expected=400)
            api.request(path, "PUT", dict(update, token=rotated, clearToken=True), expected=400)
            server.incomplete = True
            api.request(path, "PUT", dict(update, token=rotated))
            api.request(path, "PUT", update, expected=409)
            eventually(lambda: (EVENTS, rotated) in server.observed and (SNAPSHOT, rotated) in server.observed)
            eventually(lambda: source()["lastError"] == "SOURCE_READ_FAILED")
            assert api.request(inventory)["total"] == 3
            server.incomplete = False
            eventually(connected)
            current = source()
            api.request(f"/admin/sources/{source_id}?mode=live", "PUT",
                        dict(name=current["name"], active=False, revision=current["revision"]))
            eventually(lambda: source()["streamState"] == "DISCONNECTED")
            assert not any(s["id"] == source_id for s in api.request("/sources/options?mode=live"))
            print("Passed: local Manager HTTP and WebSocket auth, redaction, rotation, partial snapshot rollback and recovery")
        finally:
            server.shutdown()
            thread.join(timeout=3)


def configure_native(env):
    env["LEX_MT5_QUOTE_SOURCE_ID"] = "106"
    for role in ("QUOTE", "REFERENCE"):
        values = dict(HOST="127.0.0.1", PORT="1", LOGIN="12345",
                      PASSWORD=secrets.token_urlsafe(24), SERVER="Local-" + role, SYMBOLS="EURUSD")
        env.update({"LEX_MT5_" + role + "_" + name: value for name, value in values.items()})


def verify_native(api, eventually):
    def sources():
        return {s["id"]: s for s in api.request("/sources?mode=live") if s["intake"] == "mt5-quotes"}

    eventually(lambda: set(sources()) == {105, 106})
    rules = [r["type"] for r in api.request("/rules?mode=live") if r["dataSourceId"] == 106]
    assert sorted(rules) == [6, 11, 80], rules
    for source_id in (106, 105):
        source = sources()[source_id]
        assert source["configured"]
        path = f"/admin/sources/mt5-quotes/{source_id}?mode=live"
        view = api.request(path)
        assert "password" not in view and view.pop("hasPassword")
        assert view["server"] == ("Local-REFERENCE" if source_id == 105 else "Local-QUOTE")
        missing = api.request(f"/rules/source-requirements?mode=live&source={source_id}")
        assert ("80" in missing) == (source_id == 105)
        assert "6" not in missing and "11" not in missing and "1" in missing
        update = dict(view, name=source["name"], revision=source["revision"], active=False)
        api.request(path, "PUT", dict(update, port=2), expected=400)
        api.request(path, "PUT", dict(update, server="Different"), expected=409)
        api.request(path, "PUT", update)
        api.request(path, "PUT", update, expected=409)
        assert api.request(path)["hasPassword"] and not sources()[source_id]["active"]
        if source_id == 106:
            # Leave the primary running until we verify that pausing just the reference blocks type 80.
            api.request(path, "PUT", dict(update, active=True, revision=source["revision"] + 1))
    missing = api.request("/rules/source-requirements?mode=live&source=106")
    assert "80" in missing and "6" not in missing and "11" not in missing
    comparison = next(r for r in api.request("/rules?mode=live&type=80") if r["dataSourceId"] == 106)
    assert comparison["unavailableReason"] == missing["80"]
    api.request("/rules?mode=live", "POST", dict(comparison, enabled=True), expected=400)
    primary = sources()[106]
    api.request("/admin/sources/106?mode=live", "PUT", dict(primary, active=False))
    paused = [r for r in api.request("/rules?mode=live") if r["dataSourceId"] == 106]
    assert len(paused) == 3
    assert all(r["dataSourceName"] == primary["name"] and not r["sourceActive"] for r in paused)
    print("Passed: primary and reference feed provisioning, rule ownership, password reuse restrictions, redaction and disable")
