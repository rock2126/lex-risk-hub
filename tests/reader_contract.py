"""Run the actual read-only Manager server and Java collector with a local SDK double."""

from contextlib import nullcontext
from pathlib import Path
import os
import secrets
import socket
import sys
from threading import Thread
import time
from types import SimpleNamespace as Row
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import urlsplit

from mt5_source_fixture import MANAGER


def verify_reader(api, mysql, eventually):
    assert urlsplit(api.base).hostname == "127.0.0.1"
    import uvicorn

    root = Path(__file__).resolve().parents[1] / "backend/python-mt5-connect/server"
    sdk = MagicMock()
    sdk.MTPosition.EnPositionAction.POSITION_BUY = 0
    sdk.MTPosition.EnPositionAction.POSITION_SELL = 1
    token = secrets.token_urlsafe(32)
    auth = dict(AUTH_ENABLED="true", AUTH_MODE="internal", AUTH_INTERNAL_TOKEN=token, MT5_WS_AUTH_TOKEN="")
    with (patch.dict(os.environ, auth), patch.dict(sys.modules, {"MT5Manager": sdk}),
          patch.object(sys, "path", [str(root), str(root / "pb2"), *sys.path])):
        from risk_reader import create_app
        from pumping import EventDispatcher, PumpingEvent

        connector = Mock()
        connector.NetworkServer.return_value = "SDK-Contract"
        connector.NetworkAddress.return_value = "192.0.2.10:443"
        connector.GroupRequestArray.return_value = [Row(Group="live", Currency="USD")]
        connector.UserRequestByGroup.return_value = [
            Row(Login=701, Country="Test", Group="live", Leverage=100, Name="Test account")]
        account = Row(Login=701, Balance=100, Equity=105, Profit=5, Floating=0)
        connector.UserAccountRequestArray.return_value = [account]
        connector.SymbolRequestArray.return_value = [
            Row(Symbol="EURUSD", Path="Forex/FX/EURUSD", Point=0.00001, Digits=5,
                ContractSize=100000, CurrencyBase="EUR", CurrencyProfit="USD")]
        connector.PositionRequestByGroup.return_value = [
            Row(Login=701, Position=91, Symbol="EURUSD", Action=0, VolumeExt=57000000,
                PriceOpen=1.1, PriceCurrent=1.2, PriceSL=1.01, PriceTP=1.3, RateProfit=1)]
        connector.OrderRequestByGroup.return_value = [
            Row(Login=701, Order=92, Symbol="EURUSD", Type=2, VolumeCurrent=100, PriceOrder=1.05)]
        connector.DealRequestByGroup.return_value = []
        pool = Mock()
        pool.stats.return_value = {}
        pool.get_connection.side_effect = lambda: nullcontext(Row(api=connector))
        dispatcher = EventDispatcher()
        app = create_app(pool, Row(dispatcher=dispatcher))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False,
                                                   timeout_graceful_shutdown=3))
            worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            worker.start()
            try:
                eventually(lambda: server.started)
                entry = dict(endpoint=endpoint, token=token, serverZone="UTC")
                api.request(MANAGER + "/test?mode=live", "POST", dict(entry, token="wrong"), expected=502)
                identity = api.request(MANAGER + "/test?mode=live", "POST", entry)
                assert identity["serverName"] == "SDK-Contract"
                key = api.request(MANAGER + "?mode=live", "POST", entry)["id"]

                def source():
                    return next(s for s in api.request("/sources?mode=live") if s["id"] == key)

                def connected():
                    row = source()
                    assert not row["lastError"], row["lastError"]
                    return row["lastSuccessAt"] and row["streamState"] == "STREAMING" and dispatcher.subscriber_count()

                def inventory():
                    result = api.request(f"/sources/{key}/snapshot?mode=live")
                    return {item["kind"]: item["data"] for item in result["rows"]}

                eventually(connected)
                state = inventory()
                assert state["position"]["lots"] == 0.57 and state["position"]["side"] == "buy"
                assert state["position"]["priceSL"] == 1.01 and state["position"]["priceTP"] == 1.3
                assert state["pending"]["lots"] == 0.01
                assert state["account"]["floating"] == 0 and state["account"]["country"] == "Test"
                assert not connector.DealRequestByGroup.called
                account.Equity = 107
                connector.DealRequestByGroup.return_value = [
                    Row(Deal=93, Login=701, PositionID=91, Symbol="EURUSD", Action=0, Entry=0,
                        TimeMsc=int(time.time() * 1000), Price=1.1, VolumeExt=57000000, RateProfit=1)]
                dispatcher.dispatch(PumpingEvent.now("deal.add", {"login": 701}))
                eventually(lambda: inventory()["account"]["equity"] == 107)
                assert connector.DealRequestByGroup.called
                observed = mysql(f"SELECT kind, JSON_UNQUOTE(payload->'$.lots') FROM risk_test.live_observation "
                                 f"WHERE source_id={key} AND event_id='deal:93'").stdout.split()
                assert len(observed) == 2 and observed[0] == "open" and float(observed[1]) == 0.57, observed
                item = source()
                api.request(f"/admin/sources/{key}?mode=live", "PUT",
                            dict(name=item["name"], active=False, revision=item["revision"]))
                eventually(lambda: source()["streamState"] == "DISCONNECTED")
                print("Passed: Java to Python ASGI reader, real HTTP and WebSocket, simulated SDK, "
                      "account, position, order and incremental deal")
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                dispatcher.stop()
                assert not worker.is_alive()
