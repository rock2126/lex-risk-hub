import asyncio
from contextlib import nullcontext
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from risk_reader import create_app, validate_auth

TOKEN = "fixture-only"
INFO = "/api/v1/monitoring/server-info"
SNAPSHOT = "/api/v1/query/source-snapshot"
EVENTS = "/api/v1/ws/events"


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_MODE", "internal")
    monkeypatch.setenv("AUTH_INTERNAL_TOKEN", TOKEN)
    monkeypatch.delenv("MT5_WS_AUTH_TOKEN", raising=False)


@pytest.mark.parametrize("key,value", [
    ("AUTH_ENABLED", "false"), ("AUTH_MODE", "all"), ("AUTH_INTERNAL_TOKEN", ""),
    ("AUTH_INTERNAL_TOKEN", "bad\nvalue"), ("MT5_WS_AUTH_TOKEN", "other"),
])
def test_reader_rejects_unsafe_configuration(settings, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        validate_auth()


def test_reader_starts_only_the_order_stream_and_closes_resources(settings, monkeypatch):
    import connection_pool
    import pumping
    import risk_reader

    for key, value in {
        "MT5_ACCESS_SERVER": "broker.example:8443", "MANAGER_LOGIN": "7",
        "MANAGER_PASSWORD": "fixture-only", "MT5_PUMPING_MODE": "full",
        "MT5_WATCH_SYMBOLS": "all", "HTTP_HOST": "127.0.0.1", "HTTP_PORT": "8080",
    }.items():
        monkeypatch.setenv(key, value)
    make_pool, stream, run = Mock(), Mock(), Mock()
    monkeypatch.setattr(connection_pool, "create_pool_from_env", make_pool)
    monkeypatch.setattr(pumping, "PumpingManager", stream)
    monkeypatch.setattr(risk_reader.uvicorn, "run", run)
    risk_reader.main()
    assert make_pool.call_args.kwargs["host"] == "broker.example"
    assert make_pool.call_args.kwargs["port"] == 8443
    assert stream.call_args.kwargs["server"] == "broker.example:8443"
    assert stream.call_args.kwargs["pump_mode"] == "orders"
    stream.return_value.set_watch_symbols.assert_called_once_with([])
    stream.return_value.start.assert_called_once()
    assert run.call_args.kwargs["access_log"] is False
    stream.return_value.stop.assert_called_once()
    make_pool.return_value.shutdown.assert_called_once()


@pytest.fixture
def reader(settings):
    api = Mock()
    api.NetworkServer.return_value = "Broker-Trade"
    api.NetworkAddress.return_value = "192.0.2.10:443"
    api.UserRequestByGroup.return_value = [
        SimpleNamespace(Login=7, Group="live", Country="Test", Name="Example", Leverage=100)
    ]
    api.UserAccountRequestArray.return_value = [SimpleNamespace(Login=7, Balance=100, Floating=0)]
    api.GroupRequestArray.return_value = [SimpleNamespace(Group="live", Currency="USD")]
    for method in ("PositionRequestByGroup", "OrderRequestByGroup", "SymbolRequestArray", "DealRequestByGroup"):
        getattr(api, method).return_value = []
    pool = Mock()
    pool.stats.return_value = {}
    pool.get_connection.side_effect = lambda: nullcontext(Mock(api=api))
    return create_app(pool, Mock())


def call(reader, path, token=None, query="", method="GET", websocket=False):
    """Drive the complete ASGI routing and authentication stack without binding a socket."""
    sent = []
    headers = [(b"x-internal-token", token.encode())] if token else []
    scope = dict(type="websocket" if websocket else "http", method=method, path=path,
                 query_string=query.encode(), headers=headers, scheme="ws" if websocket else "http")

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "websocket.connect" if websocket else "http.request"}

    asyncio.run(reader(scope, receive, send))
    if websocket:
        return sent
    return sent[0]["status"], json.loads(sent[1]["body"])


def test_read_only_contract_and_http_auth(reader):
    assert {route.path for route in reader.routes} == {INFO, SNAPSHOT, EVENTS, "/health"}
    for path in (INFO, SNAPSHOT):
        assert call(reader, path)[0] == 401
        assert call(reader, path, "wrong")[0] == 401
        assert call(reader, path, TOKEN, method="POST")[0] == 405
    reader.state.pool.get_connection.assert_not_called()
    assert call(reader, "/docs")[0] == 404
    assert call(reader, "/api/v1/admin", TOKEN)[0] == 404
    assert call(reader, "/health")[0] == 200
    status, result = call(reader, INFO, TOKEN)
    assert status == 200 and result["ret_code"] == 0
    assert result["result"] == {"server_name": "Broker-Trade", "server_address": "192.0.2.10:443"}
    status, result = call(reader, SNAPSHOT, TOKEN)
    assert status == 200 and result["ret_code"] == 0
    assert result["result"]["users"][0]["country"] == "Test"
    assert result["result"]["accounts"][0]["floating"] == 0


def test_stream_accepts_header_only(reader, monkeypatch):
    from http_routers import ws

    worker = Mock()
    stop = Mock()
    monkeypatch.setattr(ws, "_make_dispatcher_thread", Mock(return_value=(worker, stop)))
    monkeypatch.setattr(ws, "_run_ws_loop", AsyncMock())
    rejected = call(reader, EVENTS, query="auth=" + TOKEN, websocket=True)
    assert rejected[-1]["code"] == 4401
    worker.start.assert_not_called()
    accepted = call(reader, EVENTS, TOKEN, websocket=True)
    welcome = json.loads(accepted[1]["text"])
    assert welcome["type"] == "welcome" and "deal.add" in welcome["event_types"]
    assert ws._make_dispatcher_thread.call_args.kwargs["invalidations_only"] is True
    worker.start.assert_called_once()
    stop.set.assert_called_once()


def test_reader_stream_omits_account_payload_and_error_details(reader):
    from http_routers.ws import _make_dispatcher_thread

    pumping = reader.state.pumping
    pumping.dispatcher.get_events.side_effect = [
        [SimpleNamespace(event_type="deal.add", timestamp=10, data={"login": 7, "balance": 100})],
        RuntimeError("sensitive details"),
    ]

    async def exercise():
        queue = asyncio.Queue()
        worker, stop = _make_dispatcher_thread(
            pumping, ["deal.add"], asyncio.get_running_loop(), queue, invalidations_only=True
        )
        worker.start()
        try:
            assert await asyncio.wait_for(queue.get(), 3) == {
                "type": "event", "event_type": "deal.add", "timestamp": 10,
            }
            assert await asyncio.wait_for(queue.get(), 3) == {
                "type": "error", "message": "Event stream unavailable",
            }
        finally:
            stop.set()
            worker.join(timeout=3)
        pumping.dispatcher.unsubscribe.assert_called_once()

    asyncio.run(exercise())
