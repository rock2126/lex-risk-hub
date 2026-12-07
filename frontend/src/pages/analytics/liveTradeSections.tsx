import { grouped } from "./liveDealer";
import type { ReactNode } from "react";
import type { ReportPanel } from "../../components/ReportLayout";
import { panel } from "./liveLedgerPanels";
import { executionFields, exposureFields } from "./useLiveLedger";
import type { LedgerSection, LedgerSectionProps } from "./liveRiskSection";
import LiveClosedDetails from "./LiveClosedDetails";
export function currencySection({
  tab,
  data,
  view,
}: LedgerSectionProps): LedgerSection {
  const { currencies, symbolExposure, legs } = data;
  const { detailTable, table, chart, kpi, aggregate } = view;
  let panels: ReportPanel[] = [],
    content: ReactNode;
  if (tab === "概览")
    panels = [
      kpi("汇总", [
        ["货币数", currencies.length],
        [
          "净敞口 USD",
          currencies.reduce((sum, r) => sum + Number(r.netUsd ?? 0), 0),
        ],
        [
          "总敞口 USD",
          currencies.reduce(
            (sum, r) => sum + Math.abs(Number(r.netUsd ?? 0)),
            0,
          ),
        ],
        ["最大敞口币种", view.ranked(currencies, "netUsd")[0]?.asset ?? "—"],
      ]),
      chart("货币净敞口（USD）", currencies, "asset", ["netUsd"]),
      table("货币敞口明细", currencies, ["asset", "netUnits", "netUsd"]),
      table("品种敞口", symbolExposure, ["symbol", ...exposureFields]),
    ];
  else
    content =
      tab === "明细"
        ? detailTable(tab, legs, [
            "ticket",
            "login",
            "symbol",
            "asset",
            "netUnits",
            "netUsd",
          ])
        : aggregate(legs, ["group", "asset"], ["netUnits", "netUsd"]);

  return { panels, content };
}
export function dailySection({
  tab,
  data,
  view,
}: LedgerSectionProps): LedgerSection {
  const { trades, days, cashFlows } = data;
  const { detailTable, table, chart, kpi, metricTotals, aggregate } = view;
  let panels: ReportPanel[] = [],
    content: ReactNode;
  if (tab === "概览")
    panels = [
      kpi(
        "日度趋势",
        metricTotals(days, [
          "tradeVolumeUsd",
          "depositUsd",
          "withdrawUsd",
          "pnlUsd",
        ]),
      ),
      chart("日成交额", days, "period", ["tradeVolumeUsd"], 4),
      chart("每日出入金", days, "period", ["depositUsd", "withdrawUsd"], 4),
      chart("每日已实现盈亏（公司）", days, "period", ["pnlUsd"], 4, true),
      table("日度汇总", days, [
        "period",
        ...executionFields,
        "depositUsd",
        "withdrawUsd",
      ]),
    ];
  else if (tab === "查询快照与下钻")
    content = detailTable(tab, days, ["period", ...executionFields], {
      field: "period",
      render: (r) =>
        detailTable(
          "day-detail",
          trades.filter((f) => f.period === r.period),
          ["login", "group", "symbol", ...executionFields],
        ),
    });
  else
    content =
      tab === "明细"
        ? detailTable(tab, trades, [
            "period",
            "group",
            "login",
            "symbol",
            ...executionFields,
          ])
        : aggregate(
            [...trades, ...cashFlows],
            ["group", "period"],
            [...executionFields, "depositUsd", "withdrawUsd"],
          );

  return { panels, content };
}
export function eodSection({
  tab,
  data,
  view,
}: LedgerSectionProps): LedgerSection {
  const { closing: actual } = data;
  const { table, chart, kpi, metricTotals } = view;
  let panels: ReportPanel[] = [],
    content: ReactNode;
  const parts = actual.map((r) => ({
    ...r,
    longLots: r.side === "buy" ? r.lots : 0,
    shortLots: r.side === "sell" ? r.lots : 0,
  }));
  panels = [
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

  return { panels, content };
}
export function positionsSection({
  tab,
  data,
  view,
  open,
}: LedgerSectionProps & { open: boolean }): LedgerSection {
  const { openPositions, trades, days, detailQuery } = data;
  const { detailTable, chart, kpi, metricTotals, aggregate, ranked } = view;
  let panels: ReportPanel[] = [],
    content: ReactNode;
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
  if (tab === "持仓明细") {
    const profit = open ? "floatingUsd" : "pnlUsd";
    panels = [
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
      panels.push(
        chart("每日已实现净盈亏", days, "period", ["pnlUsd"], 6, true),
      );
    panels.push(
      panel(
        "detail",
        "交易明细",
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
  } else if (tab === "汇总") content = aggregate(facts, ["period"], fields);
  else
    content = aggregate(facts, [tab === "按账户" ? "login" : "symbol"], fields);

  return { panels, content };
}
