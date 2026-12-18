import { bookTurnoverPanel, LiveBookTurnover } from "./BookTurnover";
import { BarChartOutlined, DollarOutlined, WarningOutlined, RiseOutlined } from "@ant-design/icons";
import { Select } from "antd";
import { riskIndicatorPanels } from "./riskIndicatorPanels";
import { exposureColumns } from "./tradingColumns";
import SymbolExposureChart from "./SymbolExposureChart";
import RiskExceptions from "./RiskExceptions";
import { CurrencyExposureCard, LiquidityBreakdown } from "./RiskExposureCards";
import { TurnoverRanking, ServerCards } from "./RiskServerPanels";
import { completeTotal, grouped, shiftDay, totals } from "./liveDealer";
import type { ReportPanel } from "../../components/ReportLayout";
import { panel, type LedgerPresentation } from "./liveLedgerPanels";
import {
  executionFields,
  accountFields,
  type LiveLedger,
} from "./useLiveLedger";
import { t } from "../../i18n/locale";
export interface LedgerSectionProps {
  data: LiveLedger;
  view: LedgerPresentation;
}
export type LedgerSection = ReportPanel[];
export function riskSection({
  data,
  view,
  alerts,
  today,
  trendDays,
  currencyScope,
  setTrendDays,
}: LedgerSectionProps & {
  alerts: boolean;
  today: string;
  trendDays: number;
  currencyScope: string;
  setTrendDays: (v: number) => void;
}): LedgerSection {
  const {
    accountBalances,
    trades,
    openPositions,
    days,
    currencies,
    symbolExposure,
  } = data;
  const { table, chart, metricTotals } = view;
  const byServer = grouped(accountBalances, ["server"], accountFields);
  const connections = new Map(data.connections.map((s) => [s.sourceName, s]));
  const todayTrades = trades.filter((r) => r.period === today);
  const todayCash = data.cashFlows.filter((r) => r.period === today);
  const trend = days.filter(
    (r) => today && String(r.period) >= shiftDay(today, 1 - trendDays),
  );
  const profitSymbols = grouped(todayTrades, ["symbol"], executionFields);
  const cashTotals = metricTotals(todayCash, ["depositUsd", "withdrawUsd"]);
  const netEquity = metricTotals(accountBalances, ["netEquityUsd"])[0][1];
  const exceptions = [
    { key: "limitBreach", types: [5, 7, 12] },
    { key: "hedgeMismatch", types: [] },
    { key: "lpAlerts", types: [] },
    { key: "dataStale", types: [6] },
  ].map(({ key, types }) => {
    const rows = data.exceptionRows.filter((r) =>
      types.includes(Number(r.ruleType)),
    );
    return {
      key,
      available: data.ready.exceptions && types.length > 0,
      count: totals(
        rows.filter((r) => Number(r.currentWindow) === 1),
        "objects",
      ),
      prevCount: totals(
        rows.filter((r) => Number(r.currentWindow) === 0),
        "objects",
      ),
    };
  });
  return [
    ...riskIndicatorPanels(
      {
        equity: data.ready.accounts
          ? completeTotal(accountBalances, "equityUsd")
          : null,
        netEquity: data.ready.accounts ? netEquity : null,
        balance: data.ready.accounts
          ? completeTotal(accountBalances, "balanceUsd")
          : null,
        margin: data.ready.accounts
          ? completeTotal(accountBalances, "marginUsd")
          : null,
        marginFree: data.ready.accounts
          ? completeTotal(accountBalances, "marginFreeUsd")
          : null,
        accountCount: data.ready.accounts ? accountBalances.length : null,
        openPositionCount: data.ready.positions ? openPositions.length : null,
        deposit: data.ready.cash ? cashTotals[0][1] : null,
        withdrawal: data.ready.cash ? cashTotals[1][1] : null,
        netDeposit:
          !data.ready.cash || todayCash.some((r) => r.amount == null)
            ? null
            : totals(todayCash, "amount"),
        floatingProfit: data.ready.accounts
          ? metricTotals(accountBalances, ["floatingUsd"])[0][1]
          : null,
        todayClosedPnl: data.ready.fills
          ? metricTotals(todayTrades, ["pnlUsd"])[0][1]
          : null,
        todayTurnoverUsd: data.ready.fills
          ? metricTotals(todayTrades, ["tradeVolumeUsd"])[0][1]
          : null,
      },
      days
        .filter((r) => String(r.period) < today)
        .map((r) => ({
          ...r,
          todayClosed: r.pnlUsd,
          turnover: r.tradeVolumeUsd,
          deposit: r.depositUsd,
          withdrawal: r.withdrawUsd,
          netDeposit: r.netDepositUsd,
        })),
      false,
      data.lp.length && data.lp.every((r) => r.pnl != null)
        ? data.lp.reduce((sum, r) => sum + Number(r.pnl), 0)
        : undefined,
    ),
    bookTurnoverPanel(
      <LiveBookTurnover dates={data.ready.fills ? data.bookDates : []} trades={trades} />,
      "A / B Book 成交额",
    ),
    {
      ...panel(
        "exceptions",
        "盈亏异常",
        alerts ? (
          <RiskExceptions rows={exceptions} />
        ) : (
          <p>{t("没有告警读取权限")}</p>
        ),
        6,
        12,
      ),
      icon: <WarningOutlined />,
      subtitle: t("（近 24 小时）"),
      fitSummary: true,
      headerAction: alerts && <a href="#/alerts">{t("查看全部告警")} →</a>,
    },
    panel(
      "symbol-chart",
      "按品种净敞口（多服务器叠加）",
      <SymbolExposureChart rows={symbolExposure} />,
      6,
      19,
      <BarChartOutlined />,
    ),
    panel(
      "currency",
      "货币敞口",
      <CurrencyExposureCard
        rows={currencies.map((r) => ({ ...r, currency: r.asset }))}
        scope={currencyScope}
        equity={typeof netEquity === "number" ? netEquity : undefined}
      />,
      6,
      19,
      <DollarOutlined />,
    ),
    {
      ...chart("盈亏趋势", trend, "period", ["pnlUsd"], 6, true, 19),
      id: "trend",
      icon: <RiseOutlined />,
      subtitle: t("（近 N 天）").replace("N", String(trendDays)),
      headerAction: (
        <Select
          aria-label={t("趋势天数")}
          size="small"
          value={trendDays}
          onChange={setTrendDays}
          options={[7, 14, 30].map((value) => ({ value, label: value + "D" }))}
        />
      ),
    },
    panel(
      "liquidity",
      "LP Breakdown",
      <LiquidityBreakdown accounts={data.lp} />,
      6,
      19,
    ),
    table("敞口明细", data.riskExposure, exposureColumns, 12, 27),
    {
      ...panel(
        "top-turnover",
        "成交额前 20 品种",
        <TurnoverRanking rows={profitSymbols} loading={false} />,
        12,
        20,
      ),
      subtitle: t("今日成交额(USD) · 由大到小"),
    },
    {
      ...panel(
        "servers",
        "各服务器明细",
        <ServerCards
          rows={byServer.map((r) => ({
            ...r,
            serverName: connections.get(String(r.server))?.name,
            connected: connections.get(String(r.server))?.connected,
            equity: r.equityUsd,
            balance: r.balanceUsd,
            margin: r.marginUsd,
            floatingProfit: r.floatingUsd,
            accountCount: r.accounts,
            openPositionCount: data.ready.positions
              ? openPositions.filter((p) => p.server === r.server).length
              : null,
            marginLevel:
              r.equityUsd != null && Number(r.marginUsd) > 0
                ? (Number(r.equityUsd) / Number(r.marginUsd)) * 100
                : null,
          }))}
        />,
        12,
        17,
      ),
      subtitle: t("各 MT5 服务器权益与浮动"),
    },
  ];
}
