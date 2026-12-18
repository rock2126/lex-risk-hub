"""Manager events must not bypass enabled HTTP authentication."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from http_routers import ws


@pytest.fixture(autouse=True)
def clean_auth(monkeypatch):
    for name in ("AUTH_ENABLED", "AUTH_MODE", "AUTH_INTERNAL_TOKEN", "MT5_WS_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def test_local_unauthenticated_mode_and_explicit_stream_token(monkeypatch):
    assert ws._check_auth(None)
    monkeypatch.setenv("MT5_WS_AUTH_TOKEN", "stream")
    assert not ws._check_auth(None)
    assert ws._check_auth("stream")


def test_enabled_auth_fails_closed_and_obeys_allowed_mode(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "true")
    assert not ws._check_auth(None)
    assert not ws._check_auth("missing")
    monkeypatch.setenv("AUTH_INTERNAL_TOKEN", "internal")
    assert ws._check_auth("internal")
    assert not ws._check_auth("错误")
    monkeypatch.setenv("AUTH_MODE", "jwt")
    assert not ws._check_auth("internal")
    monkeypatch.setenv("MT5_WS_AUTH_TOKEN", "stream")
    assert ws._check_auth("stream")
    assert not ws._check_auth("internal")


def test_header_takes_precedence_over_legacy_query(monkeypatch):
    monkeypatch.setenv("MT5_WS_AUTH_TOKEN", "stream")
    socket = AsyncMock()
    socket.headers = {"x-internal-token": "invalid"}
    monkeypatch.setattr(ws, "_send_json", AsyncMock())
    assert not asyncio.run(ws._ws_accept(socket, "stream"))
    socket.close.assert_awaited_once_with(code=4401)
