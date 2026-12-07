import { numeric } from "./analytics/RiskMetricCard";
import { riskIndicatorPanels } from "./analytics/riskIndicatorPanels";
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
  const row = totals.data?.rows[0] ?? {};
  const actual =
    lp.data?.length && lp.data.every((r) => r.pnl !== null)
      ? lp.data.reduce((sum, r) => sum + Number(r.pnl), 0)
      : undefined;
  const base = available.data?.rows.find(
    (r) => r.scopeKey === (selection || '["","",""]'),
  )?.baseline as Row | undefined;
  const orderedHistory = [...(history.data?.rows ?? [])].sort((a, b) =>
    String(a.date).localeCompare(String(b.date)),
  );
  const panels = riskIndicatorPanels(
    row,
    orderedHistory,
    Boolean(selection),
    actual,
    base,
  );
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
