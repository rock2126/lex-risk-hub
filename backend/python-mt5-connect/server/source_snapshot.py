import fnmatch
import time
import os
from concurrent.futures import ThreadPoolExecutor

from mt5_constants import MT_RET_ERR_NOTFOUND
from mt5_worker import RemoteAPI
from mt5_timeout import mt5_call_with_timeout
from mt5_utils import (
    account_pb_to_dict,
    build_mt_account,
    build_mt_deal,
    build_mt_order,
    build_mt_position,
    deal_pb_to_dict,
    get_mt5_error_code,
    mt5_error,
    order_pb_to_dict,
    position_pb_to_dict,
)


def _match_group_mask(group_name: str, mask: str) -> bool:
    if not mask or mask == "*":
        return True
    for part in mask.split(","):
        pat = part.strip()
        if not pat:
            continue
        if pat.startswith("!"):
            if fnmatch.fnmatchcase(group_name.lower(), pat[1:].lower()):
                return False
        elif fnmatch.fnmatchcase(group_name.lower(), pat.lower()):
            return True
    return False


def _format_snapshot(name, users, accounts, positions, orders, deals, groups, symbols):
    def account_row(account):
        record = account_pb_to_dict(build_mt_account(account))
        if hasattr(account, "Floating"):
            record["floating"] = float(account.Floating)
        return record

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
        "positions": [position_pb_to_dict(build_mt_position(p)) for p in positions],
        "orders": [order_pb_to_dict(build_mt_order(o)) for o in orders],
        "deals": [deal_pb_to_dict(build_mt_deal(d)) for d in deals],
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


def _try_pumping_snapshot(pool, pumping, group, from_time, to_time):
    if pumping is None or not callable(getattr(type(pumping), "get_accounts_by_group", None)):
        return None
    name = pumping.get_server_name()
    if not name:
        return None
    users = pumping.get_users_by_group(group)
    accounts = pumping.get_accounts_by_group(group)
    positions = pumping.get_positions_by_group(group)
    orders = pumping.get_orders_by_group(group)
    group_entries = pumping.get_all_groups()
    symbols = pumping.get_all_symbols()
    if (
        not isinstance(users, list)
        or not isinstance(accounts, list)
        or not isinstance(positions, list)
        or not isinstance(orders, list)
        or not isinstance(group_entries, list)
        or not isinstance(symbols, list)
    ):
        return None
    if len(users) > 20000 or len(accounts) > 20000 or len(positions) > 20000 or len(orders) > 20000:
        return None

    account_ids = {a.Login for a in accounts}
    if len(account_ids) != len(accounts):
        return None
    if {u.Login for u in users} != account_ids:
        users = pumping.get_users_by_group(group) or []
    if len(users) != len(accounts) or {u.Login for u in users} != account_ids:
        return None

    groups = [e.group for e in group_entries if _match_group_mask(getattr(e.group, "Group", ""), group)]
    deals = []
    if from_time:
        with pool.get_connection() as connection:
            api = connection.api
            if isinstance(api, RemoteAPI):
                value = api.snapshot_call("DealRequestByGroup", (group, from_time, to_time), 20)
            else:
                value = mt5_call_with_timeout(
                    lambda: api.DealRequestByGroup(group, from_time, to_time),
                    timeout=20,
                    operation="DealRequestByGroup",
                )
            if (value is False or value is None) and get_mt5_error_code(mt5_error()) == MT_RET_ERR_NOTFOUND:
                deals = []
            elif isinstance(value, (list, tuple)) and len(value) <= 20000:
                deals = value
            else:
                raise ValueError("DealRequestByGroup returned an invalid or oversized collection")

    return _format_snapshot(name, users, accounts, positions, orders, deals, groups, symbols)


def read_source_snapshot(pool, group="*", from_time=0, to_time=0, pumping=None):
    if from_time and (to_time < from_time or to_time - from_time > 86400):
        raise ValueError("Deal window must be ordered and at most one day")

    pumped = _try_pumping_snapshot(pool, pumping, group, from_time, to_time)
    if pumped is not None:
        return pumped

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
            return _format_snapshot(name, users, accounts, positions, orders, deals, groups, symbols)
        except TimeoutError:
            connection.mark_poisoned("SourceSnapshot")
            raise
