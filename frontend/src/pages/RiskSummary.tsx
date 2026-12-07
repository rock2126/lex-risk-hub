import {
  WalletOutlined,
  SafetyOutlined,
  FundOutlined,
  BarChartOutlined,
} from "@ant-design/icons";
import {
  RiskMetricCard,
  numeric,
  type RiskMetric,
} from "./analytics/RiskMetricCard";
import { money } from "./analytics/Kpis";
import { ServerStatus, useRiskPanels } from "./analytics/RiskPanels";
import { t } from "../i18n/locale";
import { useEffect, useState } from "react";
import type { LiquidityAccount } from "./Liquidity";
import ReportLayout from "../components/ReportLayout";
import { Button, Switch, Spin } from "antd";
import { usePolicy } from "../api/policy";
import { ScopeFields, allScope } from "./analytics/ScopeSelect";
import { apiUrl } from "../api/mode";
import { useResource } from "../api/client";
import type { Page, Row } from "../api/types";
import { Failure } from "../components/Results";

export default function RiskSummary() {
  const [selection, setSelection] = useState("");
  const available = useResource<Page<Row>>(
    "/reports/hub-risk/totals-scoped?size=200",
  );
  const scopeQuery = new URLSearchParams({ scope: selection || allScope });
  const totals = useResource<Page<Row>>(
    "/reports/hub-risk/totals-scoped?" + scopeQuery + "&size=1",
  );
  const history = useResource<Page<Row>>(
    "/reports/hub-risk/history-scoped?" + scopeQuery + "&size=200",
  );
  const lp = useResource<LiquidityAccount[]>("/liquidity");
  const equityValue = numeric(totals.data?.rows[0]?.equity);
  const creditValue = numeric(totals.data?.rows[0]?.credit);
  const risk = useRiskPanels(
    selection,
    totals.data?.rows[0],
    history.data?.rows ?? [],
    lp.data ?? [],
    equityValue !== undefined && creditValue !== undefined
      ? equityValue - creditValue
      : undefined,
  );
  const sources = [totals, history, lp];
  const [automatic, setAutomatic] = useState(true);
  const policy = usePolicy();
  useEffect(() => {
    if (!automatic) return;
    const timer = window.setInterval(
      () => {
        totals.reload();
        history.reload();
        lp.reload();
      },
      (policy?.refreshSec ?? 60) * 1000,
    );
    return () => window.clearInterval(timer);
  }, [automatic, policy?.refreshSec, totals.reload, history.reload, lp.reload]);
  if (sources.some((s) => s.loading)) return <Spin />;
  const error = sources.find((s) => s.error)?.error;
  if (error)
    return (
      <Failure error={error} retry={() => sources.forEach((s) => s.reload())} />
    );
  const row = totals.data?.rows[0] ?? {},
    v = (key: string) => numeric(row[key]);
  const equity = v("equity"),
    credit = v("credit"),
    bookA = v("abBookA");
  const actual =
    lp.data?.length && lp.data.every((r) => r.pnl !== null)
      ? lp.data.reduce((sum, r) => sum + Number(r.pnl), 0)
      : undefined;
  const ratio = (margin?: number) =>
    equity !== undefined && equity !== 0 && margin !== undefined
      ? (margin / equity) * 100
      : undefined;
  const groups: { title: string; metrics: RiskMetric[] }[] = [
    {
      title: t("权益与余额"),
      metrics: [
        { key: "equity", chart: "line", name: t("总权益"), value: equity },
        {
          key: "netEquity",
          chart: "line",
          name: t("净权益"),
          value:
            equity !== undefined && credit !== undefined
              ? equity - credit
              : undefined,
        },
        {
          key: "balance",
          chart: "line",
          name: t("总余额"),
          value: v("balance"),
        },
      ],
    },
    {
      title: t("保证金与风险"),
      metrics: [
        {
          key: "margin",
          name: t("占用保证金"),
          value: v("margin"),
          ratio: ratio(v("margin")),
        },
        {
          key: "marginFree",
          name: t("可用保证金"),
          value: v("marginFree"),
          ratio: ratio(v("marginFree")),
        },
      ],
    },
    {
      title: t("账户与出入金"),
      metrics: [
        {
          key: "accounts",
          chart: "bars",
          name: t("账户数"),
          value: v("accountCount"),
          count: true,
        },
        {
          key: "positions",
          chart: "bars",
          name: t("持仓数"),
          value: v("openPositionCount"),
          count: true,
        },
        { key: "deposit", name: t("入金"), value: v("deposit") },
        { key: "withdrawal", name: t("出金"), value: v("withdrawal") },
        { key: "netDeposit", name: t("净入金"), value: v("netDeposit") },
      ],
    },
    {
      title: t("盈亏表现"),
      metrics: [
        {
          key: "floating",
          chart: "line",
          signed: true,
          name: t("总浮动盈亏"),
          value: v("floatingProfit"),
        },
        {
          key: "floatChange",
          chart: "line",
          signed: true,
          name: t("总浮动盈亏变化"),
          value: v("floatingChange"),
        },
        {
          key: "todayClosed",
          chart: "line",
          signed: true,
          name: t("今日平仓盈亏"),
          value: v("todayClosedPnl"),
        },
        {
          key: "abook",
          signed: true,
          name: t("LP 实际盈亏"),
          value: actual,
          note: t("LP 表合计"),
        },
        {
          key: "bbook",
          chart: "line",
          signed: true,
          name: t("归因 B-book 盈亏"),
          value: v("abBookB"),
        },
        {
          key: "totalPnl",
          chart: "bars",
          signed: true,
          name: t("总盈亏"),
          value: v("totalPnl"),
        },
        {
          key: "turnover",
          chart: "bars",
          name: t("交易量（今日）"),
          value: v("todayTurnoverUsd"),
        },
        {
          key: "lpcost",
          muted: true,
          name: t("LP 成本"),
          value:
            !selection && actual !== undefined && bookA !== undefined
              ? -(actual + bookA)
              : undefined,
          note: t("≈ 点差/滑点等对冲成本"),
        },
      ],
    },
  ];
  const base = available.data?.rows.find(
    (r) => r.scopeKey === (selection || '["","",""]'),
  )?.baseline as Row | undefined;
  const orderedHistory = [...(history.data?.rows ?? [])].sort((a, b) =>
    String(a.date).localeCompare(String(b.date)),
  );
  const panels = groups.map((group, i) => ({
    id: ["equity", "margin", "activity", "profit"][i],
    title: group.title,
    width: [4, 3, 5, 12][i],
    height: 8,
    icon: [
      <WalletOutlined />,
      <SafetyOutlined />,
      <FundOutlined />,
      <BarChartOutlined />,
    ][i],
    fitSummary: true,
    content: (
      <div className="risk-indicators">
        {group.metrics.map((metric) => (
          <RiskMetricCard
            key={metric.key}
            metric={metric}
            base={base}
            history={orderedHistory}
          />
        ))}
      </div>
    ),
  }));
  return (
    <>
      <div className="table-toolbar">
        <ScopeFields
          rows={available.data?.rows ?? []}
          value={selection || allScope}
          onChange={(v) => setSelection(v === allScope ? "" : v)}
        />
        <label>
          <Switch size="small" checked={automatic} onChange={setAutomatic} />{" "}
          {t("自动刷新")}
        </label>
        <Button
          href={apiUrl(
            "/reports/hub-risk/exposure.csv" +
              (selection ? "?scope=" + encodeURIComponent(selection) : ""),
          )}
          download
        >
          {t("导出 CSV")}
        </Button>
        <Button
          onClick={() => {
            sources.forEach((s) => s.reload());
            risk.reload();
          }}
        >
          {t("刷新")}
        </Button>
      </div>
      <Failure error={available.error} retry={available.reload} />
      <ServerStatus server={risk.server} />
      <ReportLayout
        cellHeight={23}
        name="demo-risk-overview"
        panels={[
          ...panels,
          {
            id: "book-volume",
            title: t("A / B Book 成交额"),
            width: 6,
            height: 12,
            content: (
              <div className="ledger-metrics">
                {["A", "B"].map((book) => {
                  const [server, group, selectedBook] = JSON.parse(
                    selection || allScope,
                  );
                  const value =
                    selectedBook && selectedBook !== book.toLowerCase()
                      ? selectedBook === "hybrid"
                        ? null
                        : 0
                      : available.data?.rows.find(
                          (r) =>
                            r.scopeKey ===
                            JSON.stringify([server, group, book.toLowerCase()]),
                        )?.todayTurnoverUsd;
                  return (
                    <article key={book} className="balance-metric">
                      <h2>{book} Book</h2>
                      <strong>
                        {typeof value === "number" ? money(value) : "—"}
                      </strong>
                    </article>
                  );
                })}
              </div>
            ),
          },
          ...risk.panels,
        ]}
      />
    </>
  );
}
