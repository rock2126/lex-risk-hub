"""Read-only, group-wide baseline and deal deltas for downstream risk collectors."""
import time

from google.protobuf.json_format import MessageToDict

from mt5_timeout import mt5_call_with_timeout
from mt5_utils import (
    build_mt_account, build_mt_deal, build_mt_order, build_mt_position,
    get_mt5_error_code, mt5_error,
)


def read_source_snapshot(pool, group="*", from_time=0, to_time=0):
    if from_time and (to_time < from_time or to_time - from_time > 86400):
        raise ValueError("Deal window must be ordered and at most one day")

    def encode(message):
        return MessageToDict(message, preserving_proto_field_name=True)

    def account_row(account):
        record = encode(build_mt_account(account))
        # Protobuf omits default scalars. An explicit zero floating P&L must survive
        # even when the separate profit field is non-zero.
        if hasattr(account, "Floating"):
            record["floating"] = float(account.Floating)
        return record

    with pool.get_connection() as connection:
        api = connection.api
        deadline = time.monotonic() + 25

        def call(operation, *args):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Source snapshot deadline exceeded")
            return mt5_call_with_timeout(
                lambda: getattr(api, operation)(*args), timeout=min(20, remaining), operation=operation
            )

        def rows(operation, *args):
            value = call(operation, *args)
            if (value is False or value is None) and operation in {
                "PositionRequestByGroup", "OrderRequestByGroup", "DealRequestByGroup"
            } and get_mt5_error_code(mt5_error()) == 13:
                return []
            if not isinstance(value, (list, tuple)) or len(value) > 20000:
                raise ValueError(f"{operation} returned an invalid or oversized collection")
            return value

        try:
            name = call("NetworkServer")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Connected server name is unavailable")
            users = rows("UserRequestByGroup", group)
            accounts = rows("UserAccountRequestArray", group, 0)
            positions = rows("PositionRequestByGroup", group)
            orders = rows("OrderRequestByGroup", group)
            groups = rows("GroupRequestArray", group)
            symbols = rows("SymbolRequestArray", "*", "")
            deals = rows("DealRequestByGroup", group, from_time, to_time) if from_time else []
            return {
                "server_name": name,
                "captured_at": int(time.time() * 1000),
                "users": [
                    {"login": str(u.Login), "group": u.Group, "name": u.Name,
                     "country": getattr(u, "Country", "") or "",
                     "leverage": int(u.Leverage)}
                    for u in users
                ],
                "accounts": [account_row(a) for a in accounts],
                "positions": [encode(build_mt_position(p)) for p in positions],
                "orders": [encode(build_mt_order(o)) for o in orders],
                "deals": [encode(build_mt_deal(d)) for d in deals],
                "groups": [{"group": g.Group, "currency": g.Currency} for g in groups],
                "symbols": [
                    {"symbol": s.Symbol, "path": s.Path, "point": float(s.Point),
                     "digits": int(s.Digits), "contract_size": float(s.ContractSize),
                     "currency_base": s.CurrencyBase, "currency_profit": s.CurrencyProfit}
                    for s in symbols
                ],
            }
        except TimeoutError:
            connection.mark_poisoned("SourceSnapshot")
            raise
