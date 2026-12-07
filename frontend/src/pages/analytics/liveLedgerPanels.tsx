import type { ReactNode } from "react";
import { Button } from "antd";
import { t } from "../../i18n/locale";
import type { Row } from "../../api/types";
import type { ReportPanel } from "../../components/ReportLayout";
import { accountPage, ResultTable } from "../../components/Results";
import { downloadTable } from "./dealerTable";
import FinanceSeries from "./FinanceSeries";
import { totals, grouped } from "./liveDealer";

export const captions: Record<string, string> = {
  server: "服务器",
  login: "交易账号",
  name: "姓名",
  group: "组别",
  country: "国家",
  symbol: "品种",
  coreSymbol: "Core 品种",
  ticket: "Ticket",
  positionId: "持仓 ID",
  currency: "币种",
  baseCurrency: "基础货币",
  quoteCurrency: "报价货币",
  asset: "货币",
  netUnits: "净单位",
  netUsd: "净敞口 USD",
  longLots: "多头手数",
  shortLots: "空头手数",
  netLots: "净手数",
  lots: "手数",
  side: "方向",
  priceOpen: "开仓价",
  priceCurrent: "当前价",
  openTime: "开仓时间",
  notionalUsd: "名义额 USD",
  floatingUsd: "客户浮盈 USD",
  closedVolumeUsd: "平仓成交额 USD",
  clientPnlUsd: "客户已实现 USD",
  pnlUsd: "公司已实现 USD",
  positionCount: "持仓笔数",
  tradeVolumeUsd: "成交额 USD",
  trades: "平仓笔数",
  closedLots: "平仓手数",
  executions: "成交笔数",
  tradedLots: "成交手数",
  period: "交易日",
  accounts: "账户数",
  balanceUsd: "余额 USD",
  equityUsd: "净值 USD",
  marginUsd: "保证金 USD",
  book: "当前 Book",
  category: "类别",
  depositUsd: "入金 USD",
  withdrawUsd: "出金 USD",
  tradingDay: "日切日期",
  netNotionalUsd: "净名义额 USD",
  status: "处理状态",
  ruleType: "规则类型",
  count: "数量",
  label: "LP 账户",
  snapshotEquity: "采集净值",
  manualCurrent: "手工净值",
  beginning: "期初净值",
  pnl: "LP 盈亏",
  balance: "余额",
  equity: "净值",
  margin: "保证金",
  amount: "金额",
  gateway: "网关",
  gatewayLots: "网关申报手数",
  day: "交易日",
  realisedA: "A 已实现（当前规则试算）",
  realisedB: "B 已实现（当前规则试算）",
  lpPnl: "LP 日结盈亏",
  residual: "对账差额",
  clientId: "客户 ID",
  groupName: "组别",
  position: "持仓",
  fee: "费用",
  commission: "佣金",
  dealTime: "成交时间",
};
export const label = (key: string) => t(captions[key] ?? key);
export function dataTable(
  name: string,
  rows: Row[],
  fields: string[],
  expansion?: { field: string; render: (r: Row) => ReactNode },
) {
  return (
    <ResultTable
      preferenceKey={"mt5:" + name}
      loading={false}
      rows={rows}
      fields={fields}
      captions={Object.fromEntries(fields.map((k) => [k, label(k)]))}
      pageSize={25}
      cellLink={(key, r) =>
        key === "login" ? accountPage(r, "mt5") : undefined
      }
      expansion={expansion}
      columnActions={
        <Button
          disabled={!rows.length}
          onClick={() =>
            downloadTable(
              name,
              fields.map((k) => [k, label(k)]),
              rows,
            )
          }
        >
          {t("导出 CSV")}
        </Button>
      }
    />
  );
}
export function panel(
  id: string,
  title: string,
  content: ReactNode,
  width = 12,
  height = 10,
): ReportPanel {
  return { id, title: t(title), content, width, height };
}
export function series(
  title: string,
  rows: Row[],
  axis: string,
  fields: string[],
  line = false,
  onSelect?: (value: string) => void,
) {
  return (
    <FinanceSeries
      title={t(title)}
      labels={rows.map((r) => String(r[axis]))}
      onSelect={onSelect ? (i) => onSelect(String(rows[i][axis])) : undefined}
      series={fields.map((k, i) => ({
        name: label(k),
        color: ["#508bff", "#0fc5a4", "#f4b04a"][i % 3],
        values: rows.map((r) => (r[k] == null ? null : Number(r[k]))),
        line,
        signed: !line,
      }))}
    />
  );
}
export function metrics(items: [string, unknown][]) {
  return (
    <div className="symbol-cards panel-handle">
      {items.map(([k, v]) => (
        <article key={k} className="balance-metric">
          <h2>{label(k)}</h2>
          <strong>
            {v == null
              ? "—"
              : typeof v === "number"
                ? v.toLocaleString(undefined, { maximumFractionDigits: 2 })
                : String(v)}
          </strong>
        </article>
      ))}
    </div>
  );
}
export function ledgerPresentation(
  route: string,
  tab: string,
  setSymbol: (value: string) => void,
) {
  const detailTable = (
    title: string,
    rows: Row[],
    fields: string[],
    expansion?: { field: string; render: (r: Row) => ReactNode },
  ) => dataTable(route + "-" + title, rows, fields, expansion);
  const table = (title: string, rows: Row[], fields: string[], width = 12) =>
    panel(title, title, detailTable(title, rows, fields), width, 12);
  const chart = (
    title: string,
    rows: Row[],
    key: string,
    fields: string[],
    width = 12,
    line = false,
  ) =>
    panel(
      title,
      title,
      series(
        title,
        rows,
        key,
        fields,
        line,
        key === "symbol" ? setSymbol : undefined,
      ),
      width,
      8,
    );
  const kpi = (title: string, items: [string, unknown][], w = 12) => ({
    ...panel(title, title, metrics(items), w, 4),
    fitSummary: true,
  });
  const sum = (rows: Row[], field: string) =>
    rows.length && rows.every((r) => r[field] == null)
      ? null
      : totals(rows, field);
  const metricTotals = (rows: Row[], keys: string[]): [string, unknown][] =>
    keys.map((k) => [k, sum(rows, k)]);
  const aggregate = (rows: Row[], dims: string[], fields: string[]) =>
    detailTable(tab, grouped(rows, dims, fields), [...dims, ...fields]);
  const ranked = (rows: Row[], k: string) =>
    [...rows]
      .sort((a, b) => Math.abs(Number(b[k])) - Math.abs(Number(a[k])))
      .slice(0, 20);
  return { detailTable, table, chart, kpi, metricTotals, aggregate, ranked };
}
export type LedgerPresentation = ReturnType<typeof ledgerPresentation>;
