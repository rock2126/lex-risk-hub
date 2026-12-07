import type { Row } from "../../api/types";
import { buckets, totals } from "./liveDealer";

export const initialFilters = {
  server: "",
  fromAt: "",
  toAt: "",
  book: "",
  symbol: "",
  login: "",
  comment: "",
  commentNot: "",
  lookbackDays: "30",
  holdOp: ">",
  holdSecs: "",
  openFrom: "",
  openTo: "",
  direction: "",
  name: "",
  currency: "",
  groupMask: "",
  groups: [] as string[],
};
export type ClosedFilters = typeof initialFilters;
const tokens = (v: string) =>
  v
    .toLowerCase()
    .split(/[,;，；、]/)
    .map((x) => x.trim())
    .filter(Boolean);
export function filterClosed(rows: Row[], f: ClosedFilters) {
  const include = tokens(f.comment),
    exclude = tokens(f.commentNot),
    symbols = tokens(f.symbol),
    logins = tokens(f.login);
  const duration = Number(f.holdSecs);
  const compare: Record<string, (v: number) => boolean> = {
    ">": (v) => v > duration,
    "≥": (v) => v >= duration,
    "=": (v) => v === duration,
    "≤": (v) => v <= duration,
    "<": (v) => v < duration,
  };
  const patterns = tokens(f.groupMask).map((mask) => {
    const exclude = mask.startsWith("!");
    const pattern = Array.from(exclude ? mask.slice(1) : mask)
      .map((char) => {
        if (char === "*") return ".*";
        if (char === "?") return ".";
        return "\\^$+.()|[]{}".includes(char) ? "\\" + char : char;
      })
      .join("");
    return { exclude, regex: new RegExp("^" + pattern + "$", "i") };
  });
  const allowed = patterns.filter((p) => !p.exclude),
    denied = patterns.filter((p) => p.exclude);
  return rows.filter((r) => {
    if (
      (["server", "book", "currency", "direction"] as const).some(
        (key) => f[key] && f[key] !== r[key],
      )
    )
      return false;
    const group = String(r.group ?? "");
    if (
      denied.some((p) => p.regex.test(group)) ||
      (allowed.length && !allowed.some((p) => p.regex.test(group)))
    )
      return false;
    if (f.groups.length && !f.groups.includes(String(r.group))) return false;
    if (logins.length && !logins.includes(String(r.login))) return false;
    if (
      symbols.length &&
      !symbols.some((v) => String(r.symbol).toLowerCase().includes(v))
    )
      return false;
    if (
      !String(r.name ?? "")
        .toLowerCase()
        .includes(f.name.trim().toLowerCase())
    )
      return false;
    const remark = String(r.comment ?? "").toLowerCase();
    if (include.length && !include.some((v) => remark.includes(v)))
      return false;
    if (exclude.some((v) => remark.includes(v))) return false;
    const opened = String(r.openTimeUtc ?? "")
      .replace(" ", "T")
      .slice(0, 16);
    if (
      (f.openFrom || f.openTo) &&
      (!opened || opened < f.openFrom || (f.openTo && opened > f.openTo))
    )
      return false;
    return (
      f.holdSecs === "" ||
      (r.holdingSeconds != null && compare[f.holdOp](Number(r.holdingSeconds)))
    );
  });
}
export function netProfit(rows: Row[]) {
  return rows.some((r) => r.clientPnlUsd == null)
    ? null
    : totals(rows, "clientPnlUsd");
}
export function closedSymbols(rows: Row[]) {
  return Array.from(buckets(rows, "symbol"), ([symbol, trades]) => {
    function side(direction: string) {
      const held = trades.filter((r) => r.direction === direction);
      const lots = totals(held, "volume");
      return {
        lots,
        average:
          lots && held.every((r) => r.priceOpen != null)
            ? held.reduce(
                (sum, r) => sum + Number(r.priceOpen) * Number(r.volume),
                0,
              ) / lots
            : null,
      };
    }
    const buy = side("buy"),
      sell = side("sell");
    return {
      symbol,
      positions: trades.length,
      buyVolume: buy.lots,
      buyAvgPrice: buy.average,
      sellVolume: sell.lots,
      sellAvgPrice: sell.average,
      netVolume: buy.lots - sell.lots,
      profitUsd: netProfit(trades),
    };
  }).sort((a, b) => Math.abs(b.profitUsd ?? 0) - Math.abs(a.profitUsd ?? 0));
}
