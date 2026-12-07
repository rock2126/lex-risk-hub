import { exposureColumns, translatedColumns } from "./tradingColumns";
import { positionCell } from "./reportNumbers";
import { ServerCards, TurnoverRanking } from "./RiskServerPanels";
import { CurrencyExposureCard, LiquidityBreakdown } from "./RiskExposureCards";
import { WarningOutlined, RiseOutlined } from "@ant-design/icons";
import RiskExceptions from "./RiskExceptions";
import { Select, Tag } from "antd";
import { useState } from "react";
import { useResource } from "../../api/client";
import type { Page, Row } from "../../api/types";
import { Failure, ResultTable } from "../../components/Results";
import type { ReportPanel } from "../../components/ReportLayout";
import type { LiquidityAccount } from "../Liquidity";
import { t } from "../../i18n/locale";
import FinanceSeries from "./FinanceSeries";
import { allScope } from "./ScopeSelect";

export function ServerStatus({ server }: { server?: string }) {
  const read = useResource<Page<Row>>("/reports/hub-risk/risk-status?size=200");
  return (
    <div className="risk-servers">
      <strong>{t("服务器状态")}</strong>
      <Failure error={read.error} />
      {(read.data?.rows ?? [])
        .filter((r) => !server || r.server === server)
        .map((r) => (
          <span key={String(r.server)} title={String(r.lastSnapUtc)}>
            {["ok", "online"].includes(String(r.state).toLowerCase()) ? (
              <i
                className="server-online-dot"
                role="img"
                aria-label={t("在线")}
              />
            ) : (
              <Tag color="gold">{String(r.state)}</Tag>
            )}
            {String(r.server)} <small>{Number(r.ageSec)} s</small>
          </span>
        ))}
    </div>
  );
}

export function useRiskPanels(
  selection: string,
  totals: Row | undefined,
  history: Row[],
  accounts: LiquidityAccount[],
  netEquity?: number,
) {
  const [days, setDays] = useState(7);
  const scope = new URLSearchParams({
    scope: selection || allScope,
    size: "200",
  });
  const exposure = useResource<Page<Row>>(
    "/reports/hub-risk/exposure-scoped?" + scope,
  );
  const currencies = useResource<Page<Row>>(
    "/reports/hub-currency/currency-scoped?" + scope,
  );
  const exceptions = useResource<Page<Row>>(
    "/reports/hub-risk/risk-exceptions",
  );
  const [server] = JSON.parse(selection || allScope) as string[];
  const settled = [...history]
    .sort((a, b) => String(a.date).localeCompare(String(b.date)))
    .slice(-days);
  const points: Row[] = [...settled];
  const latest = settled.at(-1);
  if (latest?.snapshotDay && totals)
    points.push({
      date: latest.snapshotDay,
      totalPnl: totals.totalPnl,
      bbook: totals.abBookB,
      settledLp: null,
    });
  const ranked = [...(exposure.data?.rows ?? [])]
    .sort(
      (a, b) =>
        Math.abs(Number(b.netNotional)) - Math.abs(Number(a.netNotional)),
    )
    .slice(0, 15);
  const panels: ReportPanel[] = [
    {
      id: "exceptions",
      title: t("盈亏异常"),
      subtitle: t("（近 24 小时）"),
      icon: <WarningOutlined />,
      width: 6,
      height: 12,
      fitSummary: true,
      headerAction: <a href="#/alerts?status=">{t("查看全部告警")} →</a>,
      content: (
        <>
          <Failure error={exceptions.error} />
          <RiskExceptions rows={exceptions.data?.rows ?? []} />
        </>
      ),
    },
    {
      id: "symbol-chart",
      title: t("按品种净敞口（多服务器叠加）"),
      width: 6,
      height: 19,
      content: (
        <FinanceSeries
          title={t("按品种净敞口（多服务器叠加）")}
          labels={ranked.map((r) => String(r.symbol))}
          series={[
            {
              name: t("净敞口 (USD)"),
              values: ranked.map((r) =>
                r.netNotional == null ? null : Number(r.netNotional),
              ),
              color: "#508bff",
              signed: true,
            },
          ]}
        />
      ),
    },
    {
      id: "currency",
      title: t("货币敞口"),
      width: 6,
      height: 19,
      content: (
        <>
          <Failure error={currencies.error} />
          <CurrencyExposureCard
            rows={currencies.data?.rows ?? []}
            scope={selection}
            equity={netEquity}
          />
        </>
      ),
    },
    {
      id: "trend",
      title: t("盈亏趋势"),
      subtitle: t("（近 N 天）").replace("N", String(days)),
      icon: <RiseOutlined />,
      width: 6,
      height: 19,
      headerAction: (
        <Select
          aria-label={t("趋势天数")}
          value={days}
          onChange={setDays}
          size="small"
          options={[7, 14, 30].map((d) => ({ label: d + "D", value: d }))}
        />
      ),
      content: (
        <div className="risk-trend-body">
          <FinanceSeries
            title={t("盈亏趋势")}
            labels={points.map((p) => String(p.date).slice(5))}
            series={[
              ["totalPnl", t("总盈亏"), "#508bff"],
              ["bbook", t("B-book 盈亏"), "#19c7dc"],
              ...(!selection ? [["settledLp", t("LP 盈亏"), "#f5b344"]] : []),
            ].map(([key, name, color]) => ({
              name,
              color,
              line: true,
              values: points.map((p) =>
                p[key] == null ? null : Number(p[key]),
              ),
            }))}
          />
          <small>
            {selection
              ? t("LP 盈亏按全平台结算。")
              : t("LP 盈亏：今日未结，今天没有点。")}
          </small>
        </div>
      ),
    },
    {
      id: "liquidity",
      title: "LP Breakdown",
      width: 6,
      height: 19,
      content: <LiquidityBreakdown accounts={accounts} />,
    },
    {
      id: "exposure",
      title: t("敞口明细"),
      width: 12,
      height: 27,
      content: (
        <>
          <Failure error={exposure.error} />
          <ResultTable
            expansion={{
              field: "symbol",
              render: (row) => (
                <div className="report-row-details">
                  <h3>
                    {t("按服务器")} · {String(row.symbol)}
                  </h3>
                  <ResultTable
                    rows={(row.perServer as Row[]) ?? []}
                    loading={false}
                    fields={[
                      "server",
                      "longVolume",
                      "shortVolume",
                      "netVolume",
                      "positionCount",
                      "floatingUsd",
                      "todayPnl",
                    ]}
                  />
                </div>
              ),
            }}
            rows={(exposure.data?.rows ?? []).map((r) => ({
              ...r,
              servers: Array.isArray(r.perServer) ? r.perServer.length : null,
            }))}
            fields={Object.keys(exposureColumns)}
            captions={translatedColumns(exposureColumns)}
            formatCell={positionCell}
            loading={exposure.loading}
            preferenceKey="risk-exposure"
            pageSize={25}
          />
        </>
      ),
    },
    {
      id: "turnover",
      title: t("今日成交额前 20 个品种"),
      subtitle: t("成交额（USD），从高到低"),
      width: 12,
      height: 20,
      fitSummary: true,
      content: exposure.error ? (
        <Failure error={exposure.error} retry={exposure.reload} />
      ) : (
        <TurnoverRanking
          rows={exposure.data?.rows ?? []}
          loading={exposure.loading}
        />
      ),
    },
    {
      id: "servers",
      title: t("各服务器明细"),
      width: 12,
      height: 17,
      fitSummary: true,
      content: (
        <ServerCards rows={(totals?.servers as Row[] | undefined) ?? []} />
      ),
    },
  ];
  return {
    server,
    panels,
    reload() {
      exposure.reload();
      currencies.reload();
      exceptions.reload();
    },
  };
}
