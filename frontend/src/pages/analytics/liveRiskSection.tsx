import { exposureColumns } from "./tradingColumns";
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
}: LedgerSectionProps & {
  alerts: boolean;
  today: string;
}): LedgerSection {
  const {
    accountBalances,
    trades,
    openPositions,
    days,
    currencies,
    symbolExposure,
  } = data;
  const { table, chart, kpi, metricTotals, ranked } = view;
  const byServer = grouped(accountBalances, ["server"], accountFields);
  const todayTrades = trades.filter((r) => r.period === today);
  const todayCash = data.cashFlows.filter((r) => r.period === today);
  const profitSymbols = grouped(todayTrades, ["symbol"], executionFields);
  const todaysSymbols = new Map(profitSymbols.map((row) => [row.symbol, row]));
  const detail = symbolExposure.map((row) => ({
    ...row,
    closedPnl: todaysSymbols.get(row.symbol)?.pnlUsd,
    tradeVolumeUsd: todaysSymbols.get(row.symbol)?.tradeVolumeUsd,
  }));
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
    kpi(
      "权益与余额",
      metricTotals(accountBalances, [
        "equityUsd",
        "netEquityUsd",
        "balanceUsd",
      ]),
      4,
      8,
    ),
    kpi(
      "保证金与风险",
      metricTotals(accountBalances, ["marginUsd", "marginFreeUsd"]),
      3,
      8,
    ),
    kpi(
      "账户与出入金",
      [
        ["accounts", accountBalances.length],
        ["positionCount", openPositions.length],
        ...cashTotals,
        ["净入金", cashTotals.reduce((n, [, v]) => n + Number(v ?? 0), 0)],
      ],
      5,
      8,
    ),
    kpi(
      "盈亏表现",
      [
        ...metricTotals(accountBalances, ["floatingUsd"]),
        ["总浮动盈亏变化", null],
        ["今日平仓盈亏", metricTotals(todayTrades, ["pnlUsd"])[0][1]],
        [
          "LP 实际盈亏",
          data.lp.length && data.lp.every((r) => r.pnl != null)
            ? data.lp.reduce((n, r) => n + Number(r.pnl), 0)
            : null,
        ],
        ["归因 B-book 盈亏", null],
        ["总盈亏", null],
        ["交易量(今日)", metricTotals(todayTrades, ["tradeVolumeUsd"])[0][1]],
        ["LP 成本", null],
      ],
      12,
      8,
    ),
    kpi(
      "A / B Book 成交额",
      metricTotals(turnover, ["volumeAUsd", "volumeBUsd"]),
      6,
      12,
    ),
    panel(
      "exceptions",
      "盈亏异常",
      alerts ? (
        <>
          <RiskExceptions rows={exceptions} />
          <a href="#/alerts">{t("查看全部告警")} →</a>
        </>
      ) : (
        <p>{t("没有告警读取权限")}</p>
      ),
      6,
      12,
    ),
    chart(
      "按品种净敞口（多服务器叠加）",
      ranked(symbolExposure, "netNotionalUsd").slice(0, 15),
      "symbol",
      ["netNotionalUsd"],
      6,
      false,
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
    chart("已实现盈亏趋势", days, "period", ["pnlUsd"], 6, true, 19),
    panel(
      "liquidity",
      "LP Breakdown",
      <LiquidityBreakdown accounts={data.lp} />,
      6,
      19,
    ),
    table("敞口明细", detail, exposureColumns, 12, 27),
    panel(
      "top-turnover",
      "成交额前 20 品种",
      <TurnoverRanking rows={profitSymbols} loading={false} />,
      12,
      20,
    ),
    panel(
      "servers",
      "各服务器明细",
      <ServerCards
        rows={byServer.map((r) => ({
          ...r,
          equity: r.equityUsd,
          balance: r.balanceUsd,
          margin: r.marginUsd,
          floatingProfit: r.floatingUsd,
          accountCount: r.accounts,
          openPositionCount: openPositions.filter((p) => p.server === r.server)
            .length,
          marginLevel:
            Number(r.marginUsd) > 0
              ? (Number(r.equityUsd) / Number(r.marginUsd)) * 100
              : null,
        }))}
      />,
      12,
      17,
    ),
  ];
}
