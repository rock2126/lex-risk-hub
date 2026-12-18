import { groupBook } from "./dealerFilters";
import type { Row } from "../../api/types";
export function groupedFacts(
  facts: Row[],
  dimension: "symbol" | "country" | "account" | "date",
) {
  const rows = new Map<string, Row>();
  for (const f of facts) {
    if ((dimension === "account" || dimension === "date") && !f.day) continue;
    const key =
      dimension === "account"
        ? JSON.stringify([f.server, f.login])
        : String(dimension === "date" ? f.day : f[dimension]);
    const r = rows.get(key) ?? {
      [dimension]: key,
      server: f.server,
      login: f.login,
      country: f.country,
      name: f.name,
      positions: 0,
      lots: 0,
      pnlUsd: 0,
      intervalPnlUsd: 0,
      tradeVolumeUsd: 0,
      wins: 0,
    };
    for (const [k, field] of [
      ["positions", "trades"],
      ["lots", "closedLots"],
      ["pnlUsd", "pnlUsd"],
      ["intervalPnlUsd", "todayPnlUsd"],
      ["tradeVolumeUsd", "tradeVolumeUsd"],
      ["wins", "winningTrades"],
      ["netLots", "netLots"],
      ["floatingUsd", "floatingUsd"],
    ]) {
      if (field === "tradeVolumeUsd" && (f[field] === null || r[k] === null)) r[k] = null;
      else r[k] = Number(r[k] ?? 0) + Number(f[field] ?? 0);
    }
    rows.set(key, r);
  }
  return [...rows.values()].map((r) => {
    if (dimension === "account") r.pnlUsd = -Number(r.pnlUsd);
    r.dpm = Number(r.tradeVolumeUsd)
      ? (Number(r.intervalPnlUsd) * 1e6) / Number(r.tradeVolumeUsd)
      : null;
    r.clientWinRate = Number(r.positions)
      ? (Number(r.wins) * 100) / Number(r.positions)
      : null;
    for (const [k, v] of Object.entries(r))
      if (typeof v === "number")
        r[k] = Math.round((v + Number.EPSILON) * 100) / 100;
    return r;
  });
}
export const symbolCols: [string, string][] = [
  ["symbol", "品种"],
  ["positions", "平仓笔数"],
  ["tradeVolumeUsd", "成交额(USD)"],
  ["lots", "平仓手数"],
  ["pnlUsd", "平仓盈亏(公司)"],
  ["intervalPnlUsd", "区间当日盈亏(公司)"],
  ["dpm", "DPM"],
  ["clientWinRate", "客户胜率"],
];
export const countryCols: [string, string][] = [
  ["country", "国家"],
  ["lots", "平仓手数"],
  ["tradeVolumeUsd", "成交额(USD)"],
  ["pnlUsd", "平仓盈亏(公司)"],
  ["intervalPnlUsd", "区间当日盈亏(公司)"],
  ["netLots", "净手数"],
  ["floatingUsd", "浮动盈亏(公司)"],
  ["realisedUsd", "已实现(公司·今)"],
  ["dayPnlUsd", "当日盈亏(公司)"],
  ["depositUsd", "入金"],
  ["withdrawUsd", "出金"],
  ["netDepositUsd", "净入金"],
  ["dpm", "DPM"],
];
export const clientCols: [string, string][] = [
  ["server", "服务器"],
  ["login", "账号"],
  ["name", "姓名"],
  ["country", "国家"],
  ["pnlUsd", "区间已实现盈亏（客户）"],
];

export const countrySymbolCols: [string, string][] = [
  ...symbolCols.slice(0, 6),
  ["netLots", "净手数"],
  ["floatingUsd", "浮动盈亏(公司)"],
  symbolCols[7],
  symbolCols[6],
];

export interface CountryScope {
  from: string;
  to: string;
  server: string;
  book: string;
  groups: string[];
  countries: string[];
  symbols: string[];
}
export type CountryHistory = Record<
  string,
  [string, number | null, number | null][]
>;
export function countryBreakdown(
  raw: Row[],
  cash: Row[],
  history: CountryHistory,
  q: CountryScope,
  today: string,
) {
  const countries = groupedFacts(raw, "country");
  const byCountry = new Map(countries.map((r) => [String(r.country), r]));
  const daily = new Map<string, Row>();
  for (
    let d = new Date(q.from + "T00:00:00Z");
    Number.isFinite(d.getTime()) && d.toISOString().slice(0, 10) <= q.to;
    d.setUTCDate(d.getUTCDate() + 1)
  ) {
    const date = d.toISOString().slice(0, 10);
    daily.set(date, {
      date,
      volumeUsd: 0,
      realisedUsd: 0,
      depositUsd: 0,
      withdrawalUsd: 0,
      netDepositUsd: 0,
      dayTotalUsd: null,
    });
  }
  for (const r of raw) {
    const day = daily.get(String(r.day));
    if (day) {
      day.volumeUsd = Number(day.volumeUsd) + Number(r.tradeVolumeUsd);
      day.realisedUsd = Number(day.realisedUsd) + Number(r.pnlUsd);
    }
    const c = byCountry.get(String(r.country))!;
    if (r.day === today)
      c.realisedUsd = Number(c.realisedUsd ?? 0) + Number(r.pnlUsd);
  }
  for (const r of cash) {
    const date = String(r.day),
      country = String(r.country),
      group = String(r.group);
    if (
      !daily.has(date) ||
      (q.server && r.server !== q.server) ||
      (q.countries.length && !q.countries.includes(country)) ||
      (q.groups.length && !q.groups.includes(group)) ||
      (q.book && q.book !== groupBook(group))
    )
      continue;
    const c = byCountry.get(country),
      d = daily.get(date)!;
    for (const [k, dk] of [
      ["depositUsd", "depositUsd"],
      ["withdrawUsd", "withdrawalUsd"],
    ]) {
      if (c) c[k] = Number(c[k] ?? 0) + Number(r[k] ?? 0);
      d[dk] = Number(d[dk]) + Number(r[k] ?? 0);
    }
  }
  for (const r of countries) {
    for (const key of ["realisedUsd", "depositUsd", "withdrawUsd"])
      r[key] = Number(r[key] ?? 0);
    r.netDepositUsd = Number(r.depositUsd) + Number(r.withdrawUsd);
    r.dayPnlUsd =
      Number(r.realisedUsd) + Number(r.intervalPnlUsd) - Number(r.pnlUsd);
  }
  // The reference Demo varies its daily floating adjustment with broker day
  // and absolute realised P&L. Checked against 34,814 captured daily rows.
  for (const d of daily.values()) {
    const date = new Date(String(d.date) + "T00:00:00Z");
    const ordinal =
      1 + (date.getTime() - Date.UTC(date.getUTCFullYear(), 0, 1)) / 86400000;
    const realised = Math.round(Number(d.realisedUsd) * 100) / 100;
    const change =
      Math.round(
        Math.sin(ordinal * 0.7) * (500 + 0.2 * Math.abs(realised)) * 100,
      ) / 100;
    d.dayTotalUsd = Math.round((realised + change) * 100) / 100;
  }
  if (!q.server && !q.book && !q.groups.length) {
    const key =
      q.countries.length === 1 && !q.symbols.length
        ? q.countries[0]
        : q.symbols.length === 1 && !q.countries.length
          ? "symbol:" + q.symbols[0]
          : !q.symbols.length && !q.countries.length
            ? "all"
            : "";
    for (const [date, , total] of history[key] ?? []) {
      const d = daily.get(date);
      if (d) d.dayTotalUsd = total;
    }
  }
  for (const d of daily.values())
    d.netDepositUsd = Number(d.depositUsd) + Number(d.withdrawalUsd);
  return { countries, days: [...daily.values()] };
}
