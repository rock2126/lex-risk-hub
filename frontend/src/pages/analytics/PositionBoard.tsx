import { reportNumber } from "./reportNumbers";
import type { ReactNode } from "react";
import { useResource } from "../../api/client";
import { Failure, ResultTable } from "../../components/Results";
import PositionMetrics from "../../components/PositionMetrics";
import ReportLayout, { type ReportPanel } from "../../components/ReportLayout";
import type { Row } from "../../api/types";
import { t } from "../../i18n/locale";
import FinanceSeries from "./FinanceSeries";
import { BalanceMetrics, EndOfDayMetrics } from "./LedgerMetrics";

function OpenSymbolAccounts({
  symbol,
  query,
}: {
  symbol: string;
  query: string;
}) {
  const params = new URLSearchParams(query);
  params.set("dimension", "account");
  params.set("drillSymbol", symbol);
  const accounts = useResource<Row[]>(
    "/reports/hub-open/positions/breakdown?" + params,
  );
  return (
    <div className="report-row-details">
      <h3>
        {t("账户明细")} · {symbol}
      </h3>
      <Failure error={accounts.error} retry={accounts.reload} />
      <ResultTable
        formatCell={reportNumber}
        rows={accounts.data ?? []}
        loading={accounts.loading}
        pageSize={25}
        fields={[
          "server",
          "login",
          "groupName",
          "positions",
          "longLots",
          "shortLots",
          "netLots",
          "floatingUsd",
        ]}
      />
    </div>
  );
}

export function PositionBoard({
  dataset,
  query,
  details,
  onSymbol,
}: {
  dataset: string;
  query: string;
  details: ReactNode;
  onSymbol: (value: string) => void;
}) {
  const closed = dataset === "hub-report";
  const base = "/reports/" + dataset + "/positions/breakdown?" + query;
  const summary = useResource<{
    trades: number;
    lots: number;
    pnlUsd: number;
    symbols: Row[];
  }>("/reports/" + dataset + "/positions/metrics?includeSymbols=true&" + query);
  const symbols = summary.data?.symbols ?? [];
  const days = useResource<Row[]>(closed ? base + "&dimension=day" : null);
  const chart = (rows: Row[], title: string, select?: typeof onSymbol) => (
    <FinanceSeries
      labels={rows.map((r) => String(r.bucket))}
      series={[
        {
          name: t("客户盈亏"),
          color: "#508bff",
          signed: true,
          values: rows.map((r) => Number(r.pnlUsd)),
        },
      ]}
      title={title}
      onSelect={select ? (i) => select(String(rows[i].bucket)) : undefined}
    />
  );
  const pnl = closed
    ? t("按品种已实现净盈亏")
    : t("按品种浮动盈亏（客户口径，USD）");
  const panels: ReportPanel[] = [
    {
      id: "kpi",
      fitSummary: true,
      title: "",
      width: 12,
      height: 2,
      content: <PositionMetrics dataset={dataset} stats={summary.data} loading={summary.loading} />,
    },
    {
      id: "chart-bysymbol",
      title: pnl,
      width: closed ? 6 : 12,
      height: 8,
      content: chart(symbols.slice(0, 15), pnl, onSymbol),
    },
  ];
  if (closed)
    panels.push({
      id: "chart-byday",
      title: t("每日已实现净盈亏"),
      width: 6,
      height: 8,
      content: chart(days.data ?? [], t("每日已实现净盈亏")),
    });
  panels.push(
    {
      id: "positions",
      title: t("交易明细"),
      width: 12,
      height: 11,
      content: details,
    },
    {
      id: "aggregate",
      title: t("按品种汇总"),
      width: 12,
      height: 9,
      content: (
        <ResultTable
          formatCell={reportNumber}
          loading={summary.loading}
          pageSize={25}
          expansion={
            closed
              ? undefined
              : {
                  field: "bucket",
                  render: (row) => (
                    <OpenSymbolAccounts
                      symbol={String(row.bucket)}
                      query={query}
                    />
                  ),
                }
          }
          rows={symbols}
          fields={[
            "bucket",
            "trades",
            "accounts",
            "buyLots",
            "sellLots",
            "lots",
            "netLots",
            "pnlUsd",
          ]}
          preferenceKey={dataset + "-aggregate"}
        />
      ),
    },
  );
  return (
    <>
      <Failure error={summary.error ?? days.error} retry={summary.error ? summary.reload : days.reload} />
      <ReportLayout name={dataset + "-positions"} panels={panels} />
    </>
  );
}
export function LedgerBoard({
  dataset,
  query,
  details,
  enabled,
  onSymbol,
}: {
  dataset: string;
  query: string;
  details: ReactNode;
  enabled: boolean;
  onSymbol: (value: string) => void;
}) {
  const eod = dataset === "hub-eodpos";
  const chart = useResource<{ label: string; value: number }[]>(
    enabled && eod ? "/reports/hub-eodpos/rows/chart?" + query : null,
  );
  const title = t("按品种 Σ盈亏 Top15");
  const points = [...(chart.data ?? [])].sort(
    (a, b) => a.value - b.value || a.label.localeCompare(b.label),
  );
  return (
    <>
      <Failure error={chart.error} />
      <ReportLayout
        name={dataset + "-ledger"}
        panels={[
          {
            id: "kpi",
            fitSummary: true,
            title: "",
            width: 12,
            height: eod ? 2 : 4,
            content: eod ? (
              <EndOfDayMetrics query={query} enabled={enabled} />
            ) : (
              <BalanceMetrics query={query} />
            ),
          },
          ...(eod
            ? [
                {
                  id: "chart",
                  title,
                  width: 12,
                  height: 7,
                  content: (
                    <FinanceSeries
                      title={title}
                      horizontal
                      labels={points.map((p) => p.label)}
                      series={[
                        {
                          name: t("浮动盈亏"),
                          color: "#508bff",
                          signed: true,
                          values: points.map((p) => p.value),
                        },
                      ]}
                      onSelect={(i) => {
                        const point = points[i];
                        if (point) onSymbol(point.label);
                      }}
                    />
                  ),
                },
              ]
            : []),
          {
            id: "table",
            title: eod ? t("持仓明细") : t("明细"),
            width: 12,
            height: 13,
            content: details,
          },
        ]}
      />
    </>
  );
}
