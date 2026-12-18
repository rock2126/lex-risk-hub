import { completeTotal, grouped } from "./liveDealer";
import { dailyPanels } from "./dailyPanels";
import { panel, series } from "./liveLedgerPanels";
import {
  currencyColumns,
  symbolExposureColumns,
  eodColumns,
} from "./tradingColumns";
import { positionFields } from "./reportNumbers";
import { exposureFields } from "./useLiveLedger";
import type { LedgerSection, LedgerSectionProps } from "./liveRiskSection";

export function currencySection({
  data,
  view,
  onCurrency,
}: LedgerSectionProps & {
  onCurrency: (symbol: string) => void;
}): LedgerSection {
  const { currencies, symbolExposure } = data;
  const { table, kpi } = view;
  const net = completeTotal(currencies, "netUsd");
  return [
    kpi("汇总", [
      ["货币数", currencies.length],
      [
        "净敞口 USD",
        net,
      ],
      [
        "总敞口 USD",
        net == null ? null : currencies.reduce((sum, r) => sum + Math.abs(Number(r.netUsd)), 0),
      ],
      ["最大敞口币种", net == null ? "—" : view.ranked(currencies, "netUsd")[0]?.asset ?? "—"],
    ]),
    panel(
      "chart",
      "净 USD 敞口",
      series(
        "净 USD 敞口",
        view.ranked(currencies, "netUsd").slice(0, 15),
        "asset",
        ["netUsd"],
        false,
        onCurrency,
      ),
      5,
      9,
    ),
    table("货币敞口明细", currencies, currencyColumns, 7, 9),
    table("品种敞口", symbolExposure, symbolExposureColumns, 12, 10),
  ];
}
export function dailySection({ data }: LedgerSectionProps): LedgerSection {
  return dailyPanels(
    [...data.days].reverse(),
    !data.ready.fills && !data.ready.cash,
    data.ready.fills && data.ready.cash,
    "realised",
  );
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
}: LedgerSectionProps): LedgerSection {
  const facts = data.openPositions,
    fields = exposureFields;
  const { detailTable, chart, kpi, metricTotals, ranked } = view;
  const symbols = grouped(facts, ["symbol"], fields);
  return [
    kpi(
      "汇总",
      metricTotals(facts, [
        "positionCount",
        "longLots",
        "shortLots",
        "floatingUsd",
      ]),
    ),
    chart("按品种浮动盈亏（客户）", ranked(symbols, "floatingUsd"), "symbol", [
      "floatingUsd",
    ]),
    panel(
      "detail",
      "持仓明细 · Open Positions",
      detailTable(
        "positions",
        facts.map((r) => ({
          ...r,
          direction: r.side,
          volume: r.lots,
          openTimeUtc: r.openTime,
        })),
        positionFields(false),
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
  ];
}
