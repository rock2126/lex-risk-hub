"""Convert the local prototype's business fixtures to a streaming import file."""
import argparse
import gzip
import json
import os
import sqlite3
import tempfile
from urllib.parse import parse_qs, urlsplit
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    with (ROOT / name).open(encoding="utf-8") as stream:
        return json.load(stream)


def sections(reports):
    reports["hub-report"]["data"] = read("reference/closed-positions.json")
    reports["hub-balance"]["data"] = read("reference/balance-changes.json")
    reports["hub-recent"]["data"] = read("reference/all-hub-accounts.json")
    day_rows = []
    for snapshot in read("reference/eod-snapshots.json").values():
        for row in snapshot["rows"]:
            day_rows.append(dict(row, snapshotDate=snapshot["date"], platform=snapshot["platform"]))
    reports["hub-eodpos"]["data"] = {"rows": day_rows}
    clients = {}
    for response in read("reference/client-data.json")["responses"].values():
        for group in response["groups"]:
            identity = tuple((a["server"], str(a["login"])) for a in group["accounts"])
            clients.setdefault(identity, group)
    reports["hub-account"]["data"] = {"accounts": [a for g in clients.values() for a in g["accounts"]]}
    for dataset, report in reports.items():
        data = report["data"]
        if isinstance(data, list):
            yield dataset, "rows", data
            continue
        for key, value in data.items():
            if isinstance(value, list) and (not value or isinstance(value[0], dict)):
                yield dataset, key, value
            elif key in ("totals", "summary") and isinstance(value, dict):
                yield dataset, key, [value]


def products(nodes, category=""):
    for node in nodes:
        children = node.get("children") or []
        if children:
            yield from products(children, node.get("name", category))
        for symbol in node.get("symbols", []):
            yield dict(symbol, category=node.get("path") or category)


def records():
    snapshots = read("reference/browser-api.json")
    for source in snapshots["/api/data-source/options"]["rows"]:
        if source["id"] != 1:
            yield "source", source
    for schema in read("backend/src/main/resources/rule-schemas.json"):
        yield "schema", schema
    database = ROOT / "data/lex.sqlite"
    db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) if database.exists() else None

    def state(key, fallback):
        row = db.execute("SELECT body FROM state WHERE key=?", (key,)).fetchone() if db else None
        return json.loads(row[0]) if row else fallback

    rules = (json.loads(r[0]) for r in db.execute("SELECT body FROM rules ORDER BY id")) if db else read("fixtures/demo/seed-rules.json")
    for rule in rules:
        if rule["dataSourceId"] != 1:
            yield "rule", rule
    contracts = read("reference/local-contracts.json")
    for alert in state("alerts", read("reference/current-alerts.json")["rows"]):
        if alert.get("dataSourceId") == 1:
            continue
        captured = contracts.get(f"/api/alert/{alert['id']}", {})
        evidence = {key: captured[key] for key in ("ruleSnapshot", "event", "detail", "fx") if key in captured}
        yield "alert", dict(alert, evidence=dict(evidence, alert=alert))
    for kind, rows in [("category", state("mappings", snapshots["/api/symbol-category/list"]["rows"])),
                       ("profile", state("profiles", []))]:
        for row in rows:
            yield "setting", {"kind": kind, "config": row}
    if db:
        db.close()

    datasets = list(sections(read("fixtures/demo/report-data.json")))
    facts = read("reference/serving-facts.json")["facts"]
    daily = facts["/api/serving/daily?from=2026-01-01&to=2026-12-04"]
    datasets = [entry for entry in datasets if entry[:2] != ("hub-daily", "rows")]
    datasets.append(("hub-daily", "rows", daily))
    history = facts["/api/serving/risk-history?days=30"]
    history_rows = []
    for i, date in enumerate(history["dates"]):
        metrics = {key: series["values"][i] if series.get("values") else None
                   for key, series in history["series"].items()}
        history_rows.append(dict(metrics, date=date))
    datasets.append(("hub-risk", "history", history_rows))
    for target, key, collection in [
        ("hub-risk", "lp-breakdown", "rows"), ("hub-risk", "risk-exceptions", "categories"),
        ("hub-risk", "risk-status", "servers"), ("hub-abadmin", "ab-rules", None),
        ("hub-symrisk", "symbol-exposure-monitor", "rows")
    ]:
        captured = snapshots.get("/api/serving/" + key, {})
        rows = captured.get(collection, []) if collection else captured
        if isinstance(rows, list):
            datasets.append((target, key, rows))
    # Every scoped capture is a distinct observation. Do not add server totals to group totals.
    for key, section in [("risk", "totals"), ("risk-history", "history"), ("currency-exposure", "currency"), ("daily", "daily")]:
        scoped = []
        for endpoint, document in facts.items():
            url = urlsplit(endpoint)
            query = parse_qs(url.query)
            if url.path != "/api/serving/" + key or "server" not in query:
                continue
            scope = {"server": query["server"][0], "group": query.get("groups", [""])[0]}
            if key == "risk":
                scoped.append(dict(document["totals"], **scope))
            elif key == "risk-history":
                for i, date in enumerate(document["dates"]):
                    metrics = {k: v["values"][i] if v.get("values") else None for k,v in document["series"].items()}
                    scoped.append(dict(metrics, date=date, **scope))
            else:
                rows = document if isinstance(document, list) else document.get("rows", [])
                scoped.extend(dict(row, **scope) for row in rows)
        datasets.append(({"risk":"hub-risk", "risk-history":"hub-risk", "currency-exposure":"hub-currency", "daily":"hub-daily"}[key], section+"-scoped", scoped))
    catalog = read("fixtures/demo/reference-contracts.json")
    for source in snapshots["/api/data-source/options"]["rows"]:
        if source["id"] == 1:
            continue
        tree = catalog[f"/api/product/tree?dataSourceId={source['id']}"]
        datasets.append(("products", str(source["id"]), list(products(tree["roots"]))))
    accounts = contracts["/api/account/page?pageNum=1&pageSize=200"]["rows"]
    datasets.append(("accounts", "rows", [row for row in accounts if row["dataSourceId"] != 1]))
    for dataset, section, rows in datasets:
        fields = list(dict.fromkeys(k for row in rows for k in row))
        yield "section", {"dataset": dataset, "section": section, "fields": fields}
        for row in rows:
            yield "row", {"dataset": dataset, "section": section, "row": row}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        try:
            with gzip.GzipFile(fileobj=temp, mode="wb", mtime=0, filename="") as stream:
                for kind, value in records():
                    line = json.dumps([kind, value], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                    stream.write((line + "\n").encode())
            temp.flush()
            os.replace(temp.name, output)
        finally:
            Path(temp.name).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
