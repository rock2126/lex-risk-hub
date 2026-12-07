import { WarningOutlined, RiseOutlined } from "@ant-design/icons";
import { Select } from "antd";
import { riskIndicatorPanels } from "./riskIndicatorPanels";
import { exposureColumns } from "./tradingColumns";
import SymbolExposureChart from "./SymbolExposureChart";
import RiskExceptions from "./RiskExceptions";
import { CurrencyExposureCard, LiquidityBreakdown } from "./RiskExposureCards";
import { TurnoverRanking, ServerCards } from "./RiskServerPanels";
import { grouped, totals } from "./liveDealer";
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
  setTrendDays,
}: LedgerSectionProps & {
  alerts: boolean;
  today: string;
  trendDays: number;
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
  const { table, chart, kpi, metricTotals } = view;
  const byServer = grouped(accountBalances, ["server"], accountFields);
  const todayTrades = trades.filter((r) => r.period === today);
  const todayCash = data.cashFlows.filter((r) => r.period === today);
  const profitSymbols = grouped(todayTrades, ["symbol"], executionFields);
  const cashTotals = metricTotals(todayCash, ["depositUsd", "withdrawUsd"]);
  const netEquity = metricTotals(accountBalances, ["netEquityUsd"])[0][1];
  const turnover = todayTrades.map((r) => ({
    volumeAUsd:
      r.tradeVolumeUsd == null
        ? null
        : Number(r.tradeVolumeUsd) * Number(r.turnoverFractionA),
    volumeBUsd:
      r.tradeVolumeUsd == null
        ? null
        : Number(r.tradeVolumeUsd) * (1 - Number(r.turnoverFractionA)),
  }));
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
      available: types.length > 0,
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
        equity: totals(accountBalances, "equityUsd"),
        netEquity,
        balance: totals(accountBalances, "balanceUsd"),
        margin: totals(accountBalances, "marginUsd"),
        marginFree: totals(accountBalances, "marginFreeUsd"),
        accountCount: accountBalances.length,
        openPositionCount: openPositions.length,
        deposit: cashTotals[0][1],
        withdrawal: cashTotals[1][1],
        netDeposit: totals(todayCash, "amount"),
        floatingProfit: metricTotals(accountBalances, ["floatingUsd"])[0][1],
        todayClosedPnl: metricTotals(todayTrades, ["pnlUsd"])[0][1],
        todayTurnoverUsd: metricTotals(todayTrades, ["tradeVolumeUsd"])[0][1],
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
    kpi(
      "A / B Book 成交额",
      metricTotals(turnover, ["volumeAUsd", "volumeBUsd"]),
      6,
      12,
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
    ),
    panel(
      "currency",
      "货币敞口",
      <CurrencyExposureCard
        rows={currencies.map((r) => ({ ...r, currency: r.asset }))}
        scope=""
        equity={typeof netEquity === "number" ? netEquity : undefined}
      />,
      6,
      19,
    ),
    {
      ...chart("盈亏趋势", days, "period", ["pnlUsd"], 6, true, 19),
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
            connected: data.connections.find((s) => s.name === r.server)
              ?.connected,
            equity: r.equityUsd,
            balance: r.balanceUsd,
            margin: r.marginUsd,
            floatingProfit: r.floatingUsd,
            accountCount: r.accounts,
            openPositionCount: openPositions.filter(
              (p) => p.server === r.server,
            ).length,
            marginLevel:
              Number(r.marginUsd) > 0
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
