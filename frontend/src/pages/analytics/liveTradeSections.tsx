import { grouped } from "./liveDealer";
import { panel } from "./liveLedgerPanels";
import {
  currencyColumns,
  symbolExposureColumns,
  dailyColumns,
  eodColumns,
} from "./tradingColumns";
import { positionFields } from "./reportNumbers";
import { exposureFields } from "./useLiveLedger";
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
    chart("净 USD 敞口", currencies, "asset", ["netUsd"], 5, false, 9),
    table("货币敞口明细", currencies, currencyColumns, 7, 9),
    table("品种敞口", symbolExposure, symbolExposureColumns, 12, 10),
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
      [
        ...metricTotals(days, [
          "tradeVolumeUsd",
          "volumeAUsd",
          "volumeBUsd",
          "dayTotalUsd",
          "netDepositUsd",
        ]),
        ["覆盖天数", days.length],
      ],
      12,
      4,
    ),
    chart("每日成交额", days, "period", ["tradeVolumeUsd"], 4),
    chart("每日出入金", days, "period", ["depositUsd", "withdrawUsd"], 4),
    chart(
      "每日区间盈亏（公司口径）",
      days,
      "period",
      ["pnlUsd", "floatingChangeUsd", "dayTotalUsd"],
      4,
      true,
    ),
    table("日度汇总", days, dailyColumns),
  ];
}
export function eodSection({ data, view }: LedgerSectionProps): LedgerSection {
  const { closing: actual } = data;
  const { table, chart, kpi, metricTotals } = view;
  return [
    kpi("日切持仓", [
      ["持仓数", actual.length],
      ["账户数", new Set(actual.map((r) => r.login)).size],
      ["总盈亏 (原币)", actual.length ? null : 0],
      ...metricTotals(actual, ["lots"]),
    ]),
    chart(
      "按品种 Σ盈亏 Top15",
      view
        .ranked(grouped(actual, ["symbol"], ["profit"]), "profit")
        .slice(0, 15),
      "symbol",
      ["profit"],
      12,
      false,
      7,
    ),
    table("EOD 日切持仓", actual, eodColumns, 12, 13),
  ];
}
export function positionsSection({
  data,
  view,
  open,
}: LedgerSectionProps & { open: boolean }): LedgerSection {
  const { openPositions, trades, days, detailQuery } = data;
  const { detailTable, chart, kpi, metricTotals, ranked } = view;
  const closed = !open;
  const facts = open
      ? openPositions
      : trades
          .filter((r) => Number(r.trades) > 0)
          .map((r): typeof r => ({
            ...r,
            clientPnlUsd: r.pnlUsd == null ? null : -Number(r.pnlUsd),
          })),
    fields = open
      ? exposureFields
      : ["trades", "closedLots", "closedVolumeUsd", "clientPnlUsd"];
  const symbols = grouped(facts, ["symbol"], fields);
  const profit = open ? "floatingUsd" : "clientPnlUsd";
  const panels = [
    kpi(
      "汇总",
      metricTotals(
        facts,
        open
          ? ["positionCount", "longLots", "shortLots", "floatingUsd"]
          : ["trades", "closedLots", "clientPnlUsd"],
      ),
    ),
    chart(
      open ? "按品种浮动盈亏（客户）" : "按品种净盈亏（客户）",
      ranked(symbols, profit),
      "symbol",
      [profit],
      closed ? 6 : 12,
    ),
  ];
  if (closed)
    panels.push(
      chart(
        "每日盈亏走势",
        days.map((r) => ({
          ...r,
          clientPnlUsd: r.pnlUsd == null ? null : -Number(r.pnlUsd),
        })),
        "period",
        ["clientPnlUsd"],
        6,
        true,
      ),
    );
  panels.push(
    panel(
      "detail",
      open ? "在仓明细 · Open Positions" : "平仓明细 · Positions History",
      open ? (
        detailTable(
          "positions",
          openPositions.map((r) => ({
            ...r,
            direction: r.side,
            volume: r.lots,
            openTimeUtc: r.openTime,
          })),
          positionFields(false),
        )
      ) : (
        <LiveClosedDetails
          server={data.scope.data?.servers[0]}
          key={String(detailQuery)}
          query={String(detailQuery)}
        />
      ),
      12,
      11,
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
      12,
      9,
    ),
  );
  return panels;
}
