import type { Row } from "../../api/types";
export interface DealerFact extends Row {
  login: string;
  name: string;
  group: string;
  country: string;
  currency: string;
  symbol: string;
  coreSymbol: string;
  server: string;
  category: string;
  book: string;
  fractionA: number;
  turnoverFractionA: number;
}
export function totals(rows: Row[], field: string) {
  return rows.reduce((n, r) => n + Number(r[field] ?? 0), 0);
}
export function buckets(rows: Row[], key: string) {
  const map = new Map<string, Row[]>();
  for (const r of rows) {
    const value = String(r[key] ?? "");
    const bucket = map.get(value);
    if (bucket) bucket.push(r);
    else map.set(value, [r]);
  }
  return map;
}
export function summaries(rows: Row[], key: string, fields: string[]) {
  return Array.from(buckets(rows, key), ([value, items]) => {
    const row: Row = { [key]: value };
    for (const field of fields)
      row[field] = items.some((r) => r[field] != null)
        ? totals(items, field)
        : null;
    return row;
  });
}
export function periodFacts(
  rows: DealerFact[],
  scope: {
    server: string;
    groups: string[];
    book: string;
    symbols: string[];
    countries: string[];
  },
) {
  return rows
    .filter(
      (r) =>
        (!scope.server || scope.server === r.server) &&
        (!scope.groups.length || scope.groups.includes(r.group)) &&
        (!scope.book || scope.book === r.book) &&
        (!scope.symbols.length || scope.symbols.includes(r.symbol)) &&
        (!scope.countries.length || scope.countries.includes(r.country)) &&
        Number(r.trades) > 0,
    )
    .map((r): Row => ({
      ...r,
      day: r.period,
      tradeVolumeUsd: r.closedVolumeUsd,
      todayPnlUsd: null,
    }));
}
export function clientSummaries(rows: DealerFact[]) {
  return Array.from(
    buckets(
      rows.filter((r) => Number(r.trades) > 0 && r.pnlUsd != null),
      "login",
    ),
    ([login, items]) => {
      const first = items[0] as DealerFact;
      const pnlUsd = totals(items, "pnlUsd"),
        pnlA = items.reduce(
          (v, r) => v + Number(r.pnlUsd) * Number(r.fractionA),
          0,
        );
      return {
        login,
        server: first.server,
        group: first.group,
        name: first.name,
        country: first.country,
        pnlUsd,
        todayPnlUsd: pnlUsd,
        pnlA,
        pnlB: pnlUsd - pnlA,
        trades: totals(items, "trades"),
        closedLots: totals(items, "closedLots"),
      };
    },
  );
}
export function symbolRows(positions: DealerFact[], fills: DealerFact[]) {
  const facts: Row[] = [
    ...positions.map((r) => ({
      ...r,
      longLots: r.side === "buy" ? r.lots : 0,
      shortLots: r.side === "sell" ? r.lots : 0,
      netLots: Number(r.lots) * (r.side === "buy" ? 1 : -1),
      positionCount: 1,
      longVolumeUsd: r.side === "buy" ? r.notionalUsd : 0,
      shortVolumeUsd: r.side === "sell" ? r.notionalUsd : 0,
      netNotionalUsd:
        r.notionalUsd == null
          ? null
          : Number(r.notionalUsd) * (r.side === "buy" ? 1 : -1),
      unrealisedUsd: r.floatingUsd == null ? null : -Number(r.floatingUsd),
    })),
    ...fills.map((r) => ({
      ...r,
      realisedUsd: r.pnlUsd,
      volumeAUsd:
        r.tradeVolumeUsd == null
          ? null
          : Number(r.tradeVolumeUsd) * r.turnoverFractionA,
      volumeBUsd:
        r.tradeVolumeUsd == null
          ? null
          : Number(r.tradeVolumeUsd) * (1 - r.turnoverFractionA),
    })),
  ];
  const categories = new Map(
    [...positions, ...fills].map((r) => [r.symbol, r.category]),
  );
  return summaries(facts, "symbol", [
    "longLots",
    "shortLots",
    "netLots",
    "positionCount",
    "netNotionalUsd",
    "longVolumeUsd",
    "shortVolumeUsd",
    "unrealisedUsd",
    "realisedUsd",
    "tradeVolumeUsd",
    "volumeAUsd",
    "volumeBUsd",
  ]).map((r): Row => ({
    ...r,
    category: categories.get(String(r.symbol)),
    servers: 1,
  }));
}
export function shiftDay(day: string, offset: number) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}

export function grouped(rows: Row[], dimensions: string[], fields: string[]) {
  const facts = rows.map((r) => ({
    ...r,
    bucket: JSON.stringify(dimensions.map((k) => r[k] ?? "")),
  }));
  return summaries(facts, "bucket", fields).map((r) => {
    const values = JSON.parse(String(r.bucket));
    delete r.bucket;
    dimensions.forEach((k, i) => (r[k] = values[i]));
    return r;
  });
}
export function currencyLegs(positions: Row[]) {
  const legs: Row[] = [];
  for (const p of positions) {
    const units = Number(p.netUnits),
      price = Number(p.priceCurrent),
      usd =
        p.quoteUsdRate == null ? null : units * price * Number(p.quoteUsdRate);
    if (p.baseCurrency)
      legs.push({ ...p, asset: p.baseCurrency, netUnits: units, netUsd: usd });
    if (p.quoteCurrency)
      legs.push({
        ...p,
        asset: p.quoteCurrency,
        netUnits: -units * price,
        netUsd: usd == null ? null : -usd,
      });
  }
  return legs;
}
