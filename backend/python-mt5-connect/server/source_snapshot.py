import time
import os
from concurrent.futures import ThreadPoolExecutor

from google.protobuf.json_format import MessageToDict

from mt5_constants import MT_RET_ERR_NOTFOUND
from mt5_worker import RemoteAPI
from mt5_timeout import mt5_call_with_timeout
from mt5_utils import (
    build_mt_account,
    build_mt_deal,
    build_mt_order,
    build_mt_position,
    get_mt5_error_code,
    mt5_error,
)


def read_source_snapshot(pool, group="*", from_time=0, to_time=0):
    if from_time and (to_time < from_time or to_time - from_time > 86400):
        raise ValueError("Deal window must be ordered and at most one day")

    def encode(message):
        return MessageToDict(message, preserving_proto_field_name=True)

    def account_row(account):
        record = encode(build_mt_account(account))
        if hasattr(account, "Floating"):
            record["floating"] = float(account.Floating)
        return record

    with pool.get_connection() as connection:
        api = connection.api
        deadline = time.monotonic() + 25

        def call(operation, *args, client=api):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Source snapshot deadline exceeded")
            timeout = min(20, remaining)
            if isinstance(client, RemoteAPI):
                return client.snapshot_call(operation, args, timeout)
            return mt5_call_with_timeout(
                lambda: getattr(client, operation)(*args), timeout=timeout, operation=operation
            )

        def rows(operation, *args, client=api):
            value = call(operation, *args, client=client)
            if (
                (value is False or value is None)
                and operation in {"PositionRequestByGroup", "OrderRequestByGroup", "DealRequestByGroup"}
                and get_mt5_error_code(mt5_error()) == MT_RET_ERR_NOTFOUND
            ):
                return []
            if not isinstance(value, (list, tuple)) or len(value) > 20000:
                raise ValueError(f"{operation} returned an invalid or oversized collection")
            return value

        try:
            name = call("NetworkServer")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Connected server name is unavailable")

            def inventory(client):
                return (
                    rows("PositionRequestByGroup", group, client=client),
                    rows("OrderRequestByGroup", group, client=client),
                    rows("GroupRequestArray", group, client=client),
                    rows("SymbolRequestArray", "*", "", client=client),
                    rows("DealRequestByGroup", group, from_time, to_time, client=client) if from_time else [],
                )

            def independent_inventory():
                with pool.get_connection(timeout=3) as other:
                    if call("NetworkServer", client=other.api) != name:
                        raise ValueError("Snapshot connections belong to different servers")
                    return inventory(other.api)

            if os.getenv("MT5_PARALLEL_SNAPSHOT") == "1" and pool.max_connections >= 2:
                with ThreadPoolExecutor(max_workers=1) as executor:
                    inventory_future = executor.submit(independent_inventory)
                    users = rows("UserRequestByGroup", group)
                    accounts = rows("UserAccountRequestArray", group, 0)
                    positions, orders, groups, symbols, deals = inventory_future.result()
            else:
                users = rows("UserRequestByGroup", group)
                accounts = rows("UserAccountRequestArray", group, 0)
                positions, orders, groups, symbols, deals = inventory(api)
            # 两次查询之间可能开户或销户。在同一截止时间内重新核对，拒绝发布残缺快照。
            account_ids = {a.Login for a in accounts}
            if len(account_ids) != len(accounts):
                raise ValueError("Duplicate account login")
            if {u.Login for u in users} != account_ids:
                users = rows("UserRequestByGroup", group)
            if len(users) != len(accounts) or {u.Login for u in users} != account_ids:
                raise ValueError("Snapshot users and accounts differ")
            return {
                "server_name": name,
                "captured_at": int(time.time() * 1000),
                "users": [
                    {
                        "login": str(u.Login),
                        "group": u.Group,
                        "name": u.Name,
                        "country": getattr(u, "Country", "") or "",
                        "leverage": int(u.Leverage),
                    }
                    for u in users
                ],
                "accounts": [account_row(a) for a in accounts],
                "positions": [encode(build_mt_position(p)) for p in positions],
                "orders": [encode(build_mt_order(o)) for o in orders],
                "deals": [encode(build_mt_deal(d)) for d in deals],
                "groups": [{"group": g.Group, "currency": g.Currency} for g in groups],
                "symbols": [
                    {
                        "symbol": s.Symbol,
                        "path": s.Path,
                        "point": float(s.Point),
                        "digits": int(s.Digits),
                        "contract_size": float(s.ContractSize),
                        "currency_base": s.CurrencyBase,
                        "currency_profit": s.CurrencyProfit,
                    }
                    for s in symbols
                ],
            }
        except TimeoutError:
            connection.mark_poisoned("SourceSnapshot")
            raise
