import type { Row } from "../../api/types";
import type { ReportPanel } from "../../components/ReportLayout";
import { ResultTable } from "../../components/Results";
import { t } from "../../i18n/locale";
import { dailyColumns, translatedColumns } from "./tradingColumns";
import { reportNumber } from "./reportNumbers";
import FinanceSeries, { type Series } from "./FinanceSeries";
import { completeTotal } from "./liveDealer";
export function dailyPanels(
  rows: Row[],
  loading: boolean,
  completePeriod = !loading,
  basis: "interval" | "realised" = "interval",
): ReportPanel[] {
  const realised = basis === "realised";
  const pnl = realised ? "dayPnlUsd" : "dayTotalUsd";
  const pnlName = realised ? "已实现盈亏" : "区间盈亏";
  const chronological = [...rows].sort((a, b) =>
    String(a.date).localeCompare(String(b.date)),
  );
  const labels = chronological.map((r) => String(r.date).slice(5));
  const line = (
    key: string,
    name: string,
    color: string,
    extra: Partial<Series> = {},
  ): Series => ({
    name: t(name),
    color,
    values: chronological.map((r) =>
      typeof r[key] === "number" ? Number(r[key]) : null,
    ),
    ...extra,
  });
  let cumulative = 0;
  let complete = true;
  const charts = [
    {
      id: "vol",
      title: t("日成交额"),
      series: [line("volumeUsd", "成交额（USD）", "#508bff")],
    },
    {
      id: "dw",
      title: t("每日出入金"),
      series: [
        line("depositUsd", "入金", "#18c988"),
        line("withdrawalUsd", "出金", "#f55773"),
        line("netDepositUsd", "净入金", "#06b6d4", { line: true }),
      ],
    },
    {
      id: "pnl",
      title: t(realised ? "每日已实现盈亏（公司）" : "每日区间盈亏（公司）"),
      series: [
        line(pnl, pnlName, "#508bff", { signed: true }),
        line(pnl, realised ? "累计已实现盈亏" : "累计盈亏", "#06b6d4", {
          line: true,
          values: chronological.map((r) => {
            complete = complete && r[pnl] != null;
            return complete ? (cumulative += Number(r[pnl])) : null;
          }),
        }),
      ],
    },
  ];
  const amount = (key: string) =>
    rows.length ? completeTotal(rows, key) : null;
  const kpis = [
    [t("区间成交额（USD）"), amount("volumeUsd")],
    [
      t("A Book 成交额"),
      rows.some((r) => r.volumeAUsd != null) ? amount("volumeAUsd") : null,
    ],
    [
      t("B Book 成交额"),
      rows.some((r) => r.volumeBUsd != null) ? amount("volumeBUsd") : null,
    ],
    [t(pnlName), amount(pnl)],
    [
      t("区间净入金（USD）"),
      rows.some((r) => r.netDepositUsd === null)
        ? null
        : amount("netDepositUsd"),
    ],
    [t("覆盖天数"), completePeriod ? rows.length : null],
  ] as const;
  return [
    {
      id: "kpi",
      fitSummary: true,
      title: "",
      width: 12,
      height: 4,
      content: (
        <div className="dealer-kpis">
          {kpis.map(([name, n], i) => (
            <div key={name}>
              <small>{name}</small>
              <b title={String(n)}>
                {loading || n == null
                  ? "—"
                  : i === 5
                    ? n
                    : new Intl.NumberFormat("en-US", {
                        style: "currency",
                        currency: "USD",
                        notation: "compact",
                        maximumFractionDigits: 2,
                      }).format(n)}
              </b>
            </div>
          ))}
        </div>
      ),
    },
    ...charts.map((c) => ({
      id: c.id,
      title: c.title,
      width: 4,
      height: 8,
      content: (
        <FinanceSeries labels={labels} series={c.series} title={c.title} />
      ),
    })),
    {
      id: "table",
      title: t("日度汇总"),
      width: 12,
      height: 9,
      content: (
        <ResultTable
          formatCell={reportNumber}
          rows={rows}
          fields={Object.keys(dailyColumns).filter((key) =>
            !realised || !["floatingUsd", "floatingChangeUsd", "dayTotalUsd", "dpm"].includes(key))}
          captions={translatedColumns(dailyColumns)}
          loading={loading}
          preferenceKey={realised ? "live-daily-realised" : "daily-overview"}
        />
      ),
    },
  ];
}
