import { grouped } from "./liveDealer";
import { panel } from "./liveLedgerPanels";
import { executionFields, exposureFields } from "./useLiveLedger";
import type { LedgerSection, LedgerSectionProps } from "./liveRiskSection";
import LiveClosedDetails from "./LiveClosedDetails";
export function currencySection({
  data,
  view,
}: LedgerSectionProps): LedgerSection {
  const { currencies, symbolExposure } = data;
  const { table, chart, kpi } = view;
  return [
    kpi("汇总", [
      ["货币数", currencies.length],
      [
        "净敞口 USD",
        currencies.reduce((sum, r) => sum + Number(r.netUsd ?? 0), 0),
      ],
      [
        "总敞口 USD",
        currencies.reduce((sum, r) => sum + Math.abs(Number(r.netUsd ?? 0)), 0),
      ],
      ["最大敞口币种", view.ranked(currencies, "netUsd")[0]?.asset ?? "—"],
    ]),
    chart("净 USD 敞口", currencies, "asset", ["netUsd"]),
    table("货币敞口明细", currencies, ["asset", "netUnits", "netUsd"]),
    table("品种敞口", symbolExposure, ["symbol", ...exposureFields]),
  ];
}
export function dailySection({
  data,
  view,
}: LedgerSectionProps): LedgerSection {
  const { days } = data;
  const { table, chart, kpi, metricTotals } = view;
  return [
    kpi(
      "日度趋势",
      metricTotals(days, [
        "tradeVolumeUsd",
        "depositUsd",
        "withdrawUsd",
        "pnlUsd",
      ]),
    ),
    chart("每日成交额", days, "period", ["tradeVolumeUsd"], 4),
    chart("每日出入金", days, "period", ["depositUsd", "withdrawUsd"], 4),
    chart("每日已实现盈亏（公司）", days, "period", ["pnlUsd"], 4, true),
    table("日度汇总", days, [
      "period",
      ...executionFields,
      "depositUsd",
      "withdrawUsd",
    ]),
  ];
}
export function eodSection({ data, view }: LedgerSectionProps): LedgerSection {
  const { closing: actual } = data;
  const { table, chart, kpi, metricTotals } = view;
  const parts = actual.map((r) => ({
    ...r,
    longLots: r.side === "buy" ? r.lots : 0,
    shortLots: r.side === "sell" ? r.lots : 0,
  }));
  return [
    kpi("日切持仓", [
      ["positionCount", actual.length],
      ["accounts", new Set(actual.map((r) => r.login)).size],
      ...metricTotals(parts, ["longLots", "shortLots"]),
    ]),
    chart(
      "日终多空手数",
      grouped(parts, ["symbol"], ["longLots", "shortLots"]),
      "symbol",
      ["longLots", "shortLots"],
    ),
    table("持仓明细", actual, [
      "tradingDay",
      "positionId",
      "login",
      "symbol",
      "side",
      "lots",
    ]),
  ];
}
export function positionsSection({
  data,
  view,
  open,
}: LedgerSectionProps & { open: boolean }): LedgerSection {
  const { openPositions, trades, days, detailQuery } = data;
  const { detailTable, chart, kpi, metricTotals, ranked } = view;
  const positionColumns = [
    "ticket",
    "login",
    "group",
    "symbol",
    "side",
    "lots",
    "openTime",
    "priceOpen",
    "priceCurrent",
    "floatingUsd",
  ];
  const closed = !open;
  const facts = open
      ? openPositions
      : trades.filter((r) => Number(r.trades) > 0),
    fields = open
      ? exposureFields
      : ["trades", "closedLots", "closedVolumeUsd", "pnlUsd"];
  const symbols = grouped(facts, ["symbol"], fields);
  const profit = open ? "floatingUsd" : "pnlUsd";
  const panels = [
    kpi(
      "汇总",
      metricTotals(
        facts,
        open
          ? ["positionCount", "longLots", "shortLots", "floatingUsd"]
          : ["trades", "closedLots", "pnlUsd"],
      ),
    ),
    chart(
      open ? "按品种浮动盈亏（客户）" : "按品种已实现盈亏（公司）",
      ranked(symbols, profit),
      "symbol",
      [profit],
      closed ? 6 : 12,
    ),
  ];
  if (closed)
    panels.push(chart("每日已实现净盈亏", days, "period", ["pnlUsd"], 6, true));
  panels.push(
    panel(
      "detail",
      open ? "在仓明细 · Open Positions" : "平仓明细 · Positions History",
      open ? (
        detailTable("positions", openPositions, positionColumns)
      ) : (
        <LiveClosedDetails
          key={String(detailQuery)}
          query={String(detailQuery)}
        />
      ),
      12,
      15,
    ),
    panel(
      "aggregate",
      "按品种汇总",
      detailTable("by-symbol", symbols, ["symbol", ...fields], {
        field: "symbol",
        render: (r) =>
          detailTable(
            "by-login",
            grouped(
              facts.filter((f) => f.symbol === r.symbol),
              ["login"],
              fields,
            ),
            ["login", ...fields],
          ),
      }),
    ),
  );
  return panels;
}
