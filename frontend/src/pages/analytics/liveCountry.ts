import type { Row } from "../../api/types";

export interface CountrySnapshot {
  trades: Row[];
  cash: Row[];
  positions: Row[];
}

// P&L rankings report the priced subset, along with the excluded fill count.
function add(row: Row, key: string, value: unknown) {
  if (value != null) row[key] = Number(row[key] ?? 0) + Number(value);
}

function addComplete(row: Row, key: string, value: unknown) {
  if (value == null) row[key] = null;
  else if (row[key] !== null) add(row, key, value);
}

export function liveCountry(
  snapshot: CountrySnapshot,
  from: string,
  to: string,
  today: string,
) {
  const countries = new Map<string, Row>(),
    symbols = new Map<string, Row>(),
    days = new Map<string, Row>();
  function bucket(map: Map<string, Row>, field: string, value: unknown) {
    const key = String(value);
    const row = map.get(key) ?? { [field]: key };
    map.set(key, row);
    return row;
  }
  for (
    const date = new Date(from + "T00:00:00Z");
    date.toISOString().slice(0, 10) <= to;
    date.setUTCDate(date.getUTCDate() + 1)
  ) {
    const key = date.toISOString().slice(0, 10);
    days.set(key, {
      date: key,
      volumeUsd: 0,
      depositUsd: 0,
      withdrawalUsd: 0,
      dayTotalUsd: 0,
    });
  }
  for (const f of snapshot.trades) {
    for (const row of [
      bucket(countries, "country", f.country),
      bucket(symbols, "symbol", f.symbol),
    ]) {
      add(row, "positions", f.trades);
      add(row, "lots", f.lots);
      add(row, "pnlUsd", f.pnlUsd);
      add(row, "unpriced", f.unpriced);
      addComplete(row, "wins", f.wins);
      addComplete(row, "tradeVolumeUsd", f.tradeVolumeUsd);
      if (f.day === today) add(row, "realisedUsd", f.pnlUsd);
    }
    const day = days.get(String(f.day))!;
    addComplete(day, "volumeUsd", f.tradeVolumeUsd);
    add(day, "dayTotalUsd", f.pnlUsd);
  }
  for (const p of snapshot.positions) {
    for (const row of [
      bucket(countries, "country", p.country),
      bucket(symbols, "symbol", p.symbol),
    ]) {
      add(row, "netLots", p.netLots);
      addComplete(row, "floatingUsd", p.floatingUsd);
    }
  }
  function netCash(row: Row, withdrawals: string) {
    return row.depositUsd === null || row[withdrawals] === null
      ? null
      : Number(row.depositUsd ?? 0) + Number(row[withdrawals] ?? 0);
  }
  for (const f of snapshot.cash) {
    const country = bucket(countries, "country", f.country),
      day = days.get(String(f.day))!;
    addComplete(
      country,
      f.kind === "deposit" ? "depositUsd" : "withdrawUsd",
      f.amount,
    );
    addComplete(
      day,
      f.kind === "deposit" ? "depositUsd" : "withdrawalUsd",
      f.amount,
    );
  }
  for (const row of countries.values())
    row.netDepositUsd = netCash(row, "withdrawUsd");
  for (const day of days.values())
    day.netDepositUsd = netCash(day, "withdrawalUsd");
  for (const s of symbols.values())
    s.clientWinRate =
      Number(s.positions) > 0 && s.wins != null
        ? (100 * Number(s.wins)) / Number(s.positions)
        : null;
  return {
    countries: [...countries.values()],
    symbols: [...symbols.values()],
    days: [...days.values()],
  };
}
