"""Reconcile the local Live API with read-only, consistent snapshots of both configured sources."""

import argparse
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from zoneinfo import ZoneInfo

from http_smoke import Browser

ROOT = Path(__file__).resolve().parents[1]


def output(command, **kwargs):
    return subprocess.check_output(command, cwd=ROOT, text=True, **kwargs).strip()


class SourceDatabase:
    def __init__(self, config, prefix, container):
        url = urlsplit(config[prefix + "_JDBC_URL"].removeprefix("jdbc:"))
        self.reconnects = 0
        self.environment = dict(os.environ, MYSQL_PWD=config[prefix + "_PASSWORD"])
        self.command = [
            "docker",
            "exec",
            "-i",
            "-e",
            "MYSQL_PWD",
            container,
            "mysql",
            "--batch",
            "--skip-column-names",
            "--connect-timeout=15",
            "--protocol=TCP",
            "--host",
            url.hostname,
            "--port",
            str(url.port or 3306),
            "--user",
            config[prefix + "_USER"],
            "--database",
            url.path[1:],
        ]

    def read(self, sql):
        statement = (
            "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;\n"
            + sql
            + ";\nCOMMIT;"
        )
        for attempt in range(3):
            result = subprocess.run(
                self.command,
                input=statement,
                env=self.environment,
                capture_output=True,
                text=True,
                timeout=100,
            )
            if not result.returncode:
                return [line.split("\t") for line in result.stdout.splitlines()]
            match = re.search(r"ERROR (\d+)", result.stderr)
            code = match[1] if match else "unknown"
            if (
                code not in {"2002", "2003", "2006", "2012", "2013", "2026"}
                or attempt == 2
            ):
                raise RuntimeError(
                    f"Read-only source query failed with MySQL error {code}"
                )
            self.reconnects += 1
            time.sleep(1 + attempt)


def canonical_time(raw, zone):
    # Java omits trailing zeroes; Python 3.9 expects exactly three or six fractional digits.
    value = re.sub(
        r"(?<=\d)\.(\d{1,9})", lambda match: "." + match[1][:6].ljust(6, "0"), raw
    )
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone)
    return parsed.astimezone(timezone.utc)


def reconcile(api, name, counts, latest, zone):
    date_field = "dealTime"
    for kind, expected in counts.items():
        page = api.request(f"/{name}/{kind}?mode=live&size=1")
        assert page["total"] == expected, (
            f"{name}/{kind} count differs (SQL {expected}, API {page['total']})"
        )
        if kind == "deals" and latest:
            row = page["rows"][0]
            ticket, symbol, lots, business_time = latest
            assert str(row["ticket"]) == ticket, f"{name} latest ticket differs"
            assert row["symbol"] == symbol and Decimal(str(row["lots"])) == Decimal(
                lots
            ), f"{name} latest execution differs"
            assert canonical_time(row[date_field], zone) == canonical_time(
                business_time, zone
            ), f"{name} latest time differs"
    return {
        "matchedCounts": counts,
        "latestDealUtc": canonical_time(latest[3], zone).isoformat()
        if latest
        else None,
    }


def reconcile_samples(api, platform, accounts, positions):
    checks = []
    if accounts:
        login, balance, margin = accounts[0]
        account = api.request(
            f"/{platform}/accounts?mode=live&size=1&login={int(login)}"
        )["rows"][0]
        assert account["login"] == login, f"{platform} sample account differs"
        for key, reference in (("balance", balance), ("margin", margin)):
            assert abs(Decimal(str(account[key])) - Decimal(reference)) <= Decimal(
                "0.00000001"
            ), f"{platform} {key} differs"
        checks.extend(["account.balance", "account.margin"])
    if positions:
        login, ticket, symbol, side, lots = positions[0]
        query = urlencode(dict(mode="live", login=login, symbol=symbol, size=1))
        position = api.request(f"/{platform}/positions?" + query)["rows"][0]
        assert str(position["positionId"]) == ticket and position["side"] == side, (
            f"{platform} position identity or direction differs"
        )
        assert Decimal(str(position["lots"])) == Decimal(lots), (
            f"{platform} position quantity differs"
        )
        checks.extend(["position.ticket", "position.side", "position.lots"])
    return checks


def reconcile_closed_pnl(api, platform, reference):
    if not reference:
        return None
    day, symbol, currency, count, net = reference[0]
    query = urlencode(
        dict(mode="live", symbol=symbol, **{"from": day, "to": day, "size": "200"})
    )
    page = api.request(f"/{platform}/company-pnl?" + query)
    row = next(
        item
        for item in page["rows"]
        if item["symbol"] == symbol and item["currency"] == currency
    )
    assert int(row["deals"]) == int(count), (
        f"{platform} dated closed execution count differs"
    )
    assert abs(Decimal(str(row["companyClosedPnl"])) + Decimal(net)) <= Decimal(
        "0.000001"
    ), f"{platform} dated company P&L differs"
    return {"tradingDate": day, "closedExecutionsInSample": int(count)}


def verify_products(api, source, records):
    directory = api.request(f"/reports/products/{source}/directory?mode=live")
    assert directory["origin"] == "catalog"
    def decimal(value):
        return None if value is None or value == "NULL" else Decimal(str(value))
    expected = sorted((symbol, bytes.fromhex(path).decode() if path != "NULL" else None,
                       decimal(digits), decimal(contract), None if currency == "NULL" else currency)
                      for symbol, path, digits, contract, currency in records)
    actual = sorted((r["symbol"], r["path"], decimal(r["digits"]), decimal(r["contractSize"]),
                     r["currencyProfit"]) for r in directory["products"])
    assert actual == expected, f"Source {source} product details differ"
    return len(expected)


def verify():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ROOT / "data/live.env")
    args = parser.parse_args()
    compose = [
        "docker",
        "compose",
        "--env-file",
        str(ROOT / "data/risk-demo.env"),
        "--env-file",
        str(args.env_file),
    ]
    container = output(compose + ["ps", "-q", "db"])
    service = output(compose + ["ps", "-q", "api"])
    entries = json.loads(output(["docker", "inspect", service]))[0]["Config"]["Env"]
    config = dict(entry.split("=", 1) for entry in entries)
    address = output(compose + ["port", "web", "8080"])
    api = Browser("http://" + address)
    api.login(
        os.getenv("LEX_ACCEPTANCE_USER", config["LEX_ADMIN_USER"]),
        os.getenv("LEX_ACCEPTANCE_PASSWORD", config["LEX_ADMIN_PASSWORD"]),
    )
    mt5 = SourceDatabase(config, "LEX_MT5_SNAPSHOT", container)
    tables = [
        row[0]
        for row in mt5.read(
            "SELECT TABLE_NAME FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name LIKE 'mt5_deals_%'"
        )
        if re.fullmatch(r"mt5_deals_[0-9]{4}", row[0])
    ]
    if not tables:
        raise RuntimeError("No deal partitions in MT5 source")
    total = " + ".join(f"(SELECT COUNT(*) FROM {table})" for table in tables)
    newest = " UNION ALL ".join(
        f"(SELECT Deal,Symbol,VolumeExt,TimeMsc FROM {table} ORDER BY TimeMsc DESC,Deal DESC LIMIT 1)"
        for table in tables
    )
    rows = mt5.read(f"""
        SELECT (SELECT COUNT(*) FROM mt5_accounts),(SELECT COUNT(*) FROM mt5_positions),
               (SELECT COUNT(*) FROM mt5_orders),{total};
        SELECT Deal,Symbol,VolumeExt/100000000,TimeMsc FROM ({newest}) d ORDER BY TimeMsc DESC,Deal DESC LIMIT 1
        """)
    mt5_zone = ZoneInfo(config["LEX_MT5_SERVER_ZONE"])
    result = {
        "mt5": reconcile(
            api,
            "mt5",
            dict(zip(("accounts", "positions", "orders", "deals"), map(int, rows[0]))),
            next(iter(rows[1:]), None),
            mt5_zone,
        )
    }
    accounts = mt5.read(
        "SELECT Login,Balance,Margin FROM mt5_accounts ORDER BY Login LIMIT 1"
    )
    positions = mt5.read(
        "SELECT Login,Position,Symbol,IF(Action=0,'buy','sell'),VolumeExt/100000000 FROM mt5_positions ORDER BY TimeUpdateMsc DESC,Position DESC LIMIT 1"
    )
    result["mt5"]["matchedSampleFields"] = reconcile_samples(
        api, "mt5", accounts, positions
    )
    # Group raw closing legs on the most recent execution date using broker wall time.
    day = (
        canonical_time(result["mt5"]["latestDealUtc"], timezone.utc)
        .astimezone(mt5_zone)
        .date()
        .isoformat()
        if result["mt5"]["latestDealUtc"]
        else None
    )
    if day:
        legs = " UNION ALL ".join(
            f"SELECT Login,Symbol,Profit,Commission,Storage,Fee FROM {table} WHERE TimeMsc>='{day}' AND TimeMsc<DATE_ADD('{day}',INTERVAL 1 DAY) AND Action IN (0,1) AND Entry IN (1,2,3)"
            for table in tables
        )
        reference = mt5.read(
            f"SELECT '{day}',d.Symbol,g.Currency,COUNT(*),SUM(d.Profit+d.Commission+d.Storage+d.Fee) FROM ({legs}) d JOIN mt5_users u ON u.Login=d.Login JOIN mt5_groups g ON g.`Group`=u.`Group` GROUP BY d.Symbol,g.Currency ORDER BY COUNT(*) DESC,d.Symbol,g.Currency LIMIT 1"
        )
        result["mt5"]["matchedClosedPnl"] = reconcile_closed_pnl(api, "mt5", reference)
    sources = api.request("/sources?mode=live")
    source = next(s for s in sources if s["id"] == 103)
    assert source["configured"] and source["lastSuccessAt"] and not source["lastError"]
    result["mt5"]["lastCollectionUtc"] = source["lastSuccessAt"]
    result["mt5"]["sourceAsOfUtc"] = source["sourceAsOf"]
    result["mt5"]["transportReconnects"] = mt5.reconnects
    rules = api.request("/rules?mode=live")
    alerts = api.request("/alerts?mode=live&size=1")
    result["liveRisk"] = {
        "configuredRules": len(rules),
        "enabledRules": sum(bool(r["enabled"]) for r in rules),
        "alerts": alerts["total"],
    }
    from live_extensions import verify as verify_extensions

    result["mt5"]["matchedProducts"] = verify_products(api, 103, mt5.read(
        "SELECT Symbol,HEX(Path),Digits,ContractSize,CurrencyProfit FROM mt5_symbols"))
    result["extendedReports"] = verify_extensions(
        api, mt5, tables, config["LEX_MT5_SERVER_ZONE"]
    )
    result["checkedAtUtc"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    verify()
