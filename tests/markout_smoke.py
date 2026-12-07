"""Check markout signs, timestamp precision, staleness, idempotency and atomic rollback in an isolated ledger."""

from datetime import datetime, timedelta, timezone


def verify(api):
    # Opening buy 11 in the disposable MT5 snapshot fixture, executed at 1.05.
    at = datetime(2026, 1, 5, 10, 1, tzinfo=timezone.utc)
    symbol = "EURUSD"
    login = "7"

    def ts(seconds):
        return (at + timedelta(seconds=seconds)).isoformat()

    def tick(second, bid, ask, seq=0):
        return dict(symbol=symbol, at=ts(second), sequence=seq, bid=bid, ask=ask)

    endpoint = "/admin/quote-history/103?mode=live"
    quotes = dict(
        ticks=[
            tick(5, 8, 10),
            tick(30, 11, 13),
            tick(30, 12, 14, 1),
            tick(118, 19, 21),
            tick(120.01, 99, 101),
        ]
    )
    api.request(endpoint, "POST", quotes)
    assert api.request(endpoint, "POST", quotes) == {"inserted": 0, "duplicates": 5}
    api.request(
        endpoint, "POST", dict(ticks=[tick(120, 19, 21), tick(5, 9, 11)]), expected=409
    )
    url = "/analysis/markout/103"
    row = api.request(url + "?mode=live&login=" + login)["rows"][0]
    assert (
        row["markout5s"] == 7.95 and row["markout30s"] == 11.95 and row["markout120s"] is None
    )
    assert len(api.request(url + "/csv?mode=live&login=" + login)) == 2
    api.request(url + "?login=" + login, expected=404)
    print(
        "Passed: signed execution markout, same-microsecond ordering, stale and future quote exclusion, duplicate and conflicting batches"
    )
