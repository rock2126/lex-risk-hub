import { useResource } from "../../api/client";
import type { Row } from "../../api/types";
import type { LiquidityAccount } from "../Liquidity";
import type { DealerFact } from "./liveDealer";
import { grouped, currencyLegs, buckets, totals } from "./liveDealer";
export const executionFields = [
  "executions",
  "trades",
  "tradedLots",
  "closedLots",
  "tradeVolumeUsd",
  "pnlUsd",
];
export const exposureFields = [
  "positionCount",
  "longLots",
  "shortLots",
  "netLots",
  "netNotionalUsd",
  "floatingUsd",
];
export const accountFields = [
  "accounts",
  "equityUsd",
  "balanceUsd",
  "marginUsd",
  "floatingUsd",
];

interface LedgerQuery {
  today: string;
  route: string;
  from: string;
  to: string;
  login: string;
  symbol: string;
  groups: string[];
  alerts: boolean;
  historical: boolean;
  book: string;
  assets: string[];
  server: string;
}
export function useLiveLedger({
  route,
  from,
  to,
  login,
  symbol,
  groups,
  alerts,
  historical,
  book,
  assets,
  today,
  server,
}: LedgerQuery) {
  const risk = route === "hub-risk",
    currency = route === "hub-currency",
    daily = route === "hub-daily",
    open = route === "hub-open",
    eod = route === "hub-eodpos";
  const dateQuery =
    from && to && from <= to ? "?" + new URLSearchParams({ from, to }) : "";
  const positions = useResource<DealerFact[]>(
    risk || currency || open ? "/mt5/dealer/positions" : null,
  );
  const fills = useResource<DealerFact[]>(
    historical && dateQuery
      ? "/mt5/dealer/fills" +
          dateQuery +
          (risk ? "&historicalTurnover=true" : "")
      : null,
  );
  const cash = useResource<Row[]>(
    (daily || risk) && dateQuery ? "/mt5/dealer/cash" + dateQuery : null,
  );
  const accounts = useResource<Row[]>(risk ? "/mt5/dealer/accounts" : null);
  const closing = useResource<Row[]>(
    eod && to ? "/mt5/dealer/eod?to=" + to : null,
  );
  const lp = useResource<LiquidityAccount[]>(risk ? "/liquidity" : null);
  const connections = useResource<
    { name: string; sourceName: string; connected: number | boolean }[]
  >(risk ? "/sources/connections" : null);
  const exceptions = useResource<Row[]>(
    risk && alerts ? "/alerts/risk-exceptions" : null,
  );
  const scope = useResource<{ groups: string[]; servers: string[] }>(
    eod ? null : "/reports/hub-balance/options",
  );
  const readers = [
    positions,
    fills,
    cash,
    accounts,
    closing,
    lp,
    exceptions,
    connections,
    scope,
  ];
  const refresh = () => readers.forEach((r) => r.reload());
  const selected = (r: Row) =>
    (!book || r.book === book) &&
    (!server || r.server === server) &&
    (!login || String(r.login) === login) &&
    (!groups.length || groups.includes(String(r.group)));
  const trades = (fills.data ?? []).filter(
    (r) => selected(r) && (!symbol || r.symbol === symbol),
  );
  const openPositions = (positions.data ?? [])
    .filter((r) => selected(r) && (!symbol || r.symbol === symbol))
    .map((r): Row => ({
      ...r,
      positionCount: 1,
      longLots: r.side === "buy" ? Number(r.lots) : 0,
      shortLots: r.side === "sell" ? Number(r.lots) : 0,
      netLots: (r.side === "buy" ? 1 : -1) * Number(r.lots),
      netNotionalUsd:
        r.notionalUsd == null
          ? null
          : (r.side === "buy" ? 1 : -1) * Number(r.notionalUsd),
    }));
  const accountBalances: Row[] = (accounts.data ?? [])
    .filter(selected)
    .map((r) => ({ ...r, accounts: 1 }));
  const allLegs = currencyLegs(openPositions);
  const assetOptions = [...new Set(allLegs.map((r) => String(r.asset)))].sort();
  const legs = allLegs.filter(
    (r) => !assets.length || assets.includes(String(r.asset)),
  );
  const matchedPositions = openPositions.filter(
    (r) =>
      !assets.length ||
      assets.includes(String(r.baseCurrency)) ||
      assets.includes(String(r.quoteCurrency)),
  );
  const positionsBySymbol = buckets(matchedPositions, "symbol");
  const symbolExposure = grouped(
    matchedPositions,
    ["symbol"],
    exposureFields,
  ).map((row): Row => {
    const positions = positionsBySymbol.get(String(row.symbol))!;
    function average(side: string) {
      const held = positions.filter((p) => p.side === side);
      const lots = totals(held, "lots");
      return lots
        ? held.reduce(
            (sum, p) => sum + Number(p.lots) * Number(p.priceOpen),
            0,
          ) / lots
        : null;
    }
    return {
      ...row,
      absUsd:
        row.netNotionalUsd == null
          ? null
          : Math.abs(Number(row.netNotionalUsd)),
      accounts: new Set(positions.map((p) => p.login)).size,
      servers: new Set(positions.map((p) => p.server)).size,
      longVolume: row.longLots,
      shortVolume: row.shortLots,
      netVolume: row.netLots,
      netNotional: row.netNotionalUsd,
      longAvgPrice: average("buy"),
      shortAvgPrice: average("sell"),
      currentPrice: positions[0].priceCurrent,
    };
  });
  const currencies = grouped(legs, ["asset"], ["netUnits", "netUsd"]).map(
    (row): Row => ({
      ...row,
      currency: row.asset,
      netVolume: row.netUnits,
      rate:
        row.netUsd != null && row.netUnits != null && Number(row.netUnits) !== 0
          ? Number(row.netUsd) / Number(row.netUnits)
          : null,
      exposureM: row.netUsd == null ? null : Number(row.netUsd) / 1e6,
    }),
  );
  const cashFlows: Row[] = (cash.data ?? []).filter(selected).map((r) => ({
    ...r,
    [r.kind === "deposit" ? "depositUsd" : "withdrawUsd"]: r.amount,
  }));
  const unknownCashDays = new Set(
    cashFlows.filter((r) => r.amount == null).map((r) => r.period),
  );
  const tradingDays = new Set(trades.map((r) => r.period));
  const days = grouped(
    [
      ...trades.map((r) => ({
        ...r,
        volumeAUsd:
          r.tradeVolumeUsd == null
            ? null
            : Number(r.tradeVolumeUsd) * r.turnoverFractionA,
        volumeBUsd:
          r.tradeVolumeUsd == null
            ? null
            : Number(r.tradeVolumeUsd) * (1 - r.turnoverFractionA),
      })),
      ...cashFlows,
    ],
    ["period"],
    [
      ...executionFields,
      "volumeAUsd",
      "volumeBUsd",
      "depositUsd",
      "withdrawUsd",
    ],
  )
    .map((r): Row => ({
      ...r,
      date: r.period,
      volumeUsd: fills.data && !tradingDays.has(r.period) ? 0 : r.tradeVolumeUsd,
      volumeAUsd: fills.data && !tradingDays.has(r.period) ? 0 : r.volumeAUsd,
      volumeBUsd: fills.data && !tradingDays.has(r.period) ? 0 : r.volumeBUsd,
      dayPnlUsd: fills.data && !tradingDays.has(r.period) ? 0 : r.pnlUsd,
      withdrawalUsd: r.withdrawUsd,
      netDepositUsd:
        !cash.data || unknownCashDays.has(r.period)
          ? null
          : Number(r.depositUsd ?? 0) + Number(r.withdrawUsd ?? 0),
    }))
    .sort((a, b) => String(a.period).localeCompare(String(b.period)));
  const todayFills = grouped(
    trades.filter((r) => r.period === today),
    ["symbol"],
    executionFields,
  );
  const fillsBySymbol = new Map(todayFills.map((r) => [r.symbol, r]));
  const riskExposure = symbolExposure.map((r) => ({
    ...r,
    closedPnl: fillsBySymbol.get(r.symbol)?.pnlUsd,
    tradeVolumeUsd: fillsBySymbol.get(r.symbol)?.tradeVolumeUsd,
  }));
  const loading = readers.some((r) => r.loading),
    error = readers.find((r) => r.error)?.error;

  return {
    ready: {
      accounts: !!accounts.data,
      positions: !!positions.data,
      cash: !!cash.data,
      fills: !!fills.data,
      closing: !!closing.data,
      exceptions: !!exceptions.data,
    },
    bookDates: [
      ...new Set(
        (fills.data ?? [])
          .map((r) => String(r.period))
          .filter((date) => date < today),
      ),
    ]
      .sort()
      .slice(-7)
      .concat(today),
    riskExposure,
    unpriced: accountBalances.some((r) => r.equityUsd == null) ||
      matchedPositions.some((r) => r.notionalUsd == null || r.floatingUsd == null) ||
      trades.some((r) => r.tradeVolumeUsd == null || r.pnlUsd == null) ||
      unknownCashDays.size > 0,
    connections: connections.data ?? [],
    exceptionRows: exceptions.data ?? [],
    assetOptions,
    scope,
    refresh,
    refreshIfIdle: () => readers.forEach((r) => r.refreshIfIdle()),
    loading,
    error,
    trades,
    openPositions,
    accountBalances,
    symbolExposure,
    legs,
    currencies,
    cashFlows,
    days,

    lp: lp.data ?? [],
    closing: (closing.data ?? []).filter(
      (r) => (!login || r.login === login) && (!symbol || r.symbol === symbol),
    ),
  };
}
export type LiveLedger = ReturnType<typeof useLiveLedger>;
