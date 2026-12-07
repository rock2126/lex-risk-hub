import { grouped } from "./liveDealer";
import type { ReactNode } from "react";
import type { ReportPanel } from "../../components/ReportLayout";
import { panel, metrics, type LedgerPresentation } from "./liveLedgerPanels";
import {
  executionFields,
  exposureFields,
  accountFields,
  type LiveLedger,
} from "./useLiveLedger";
import { t } from "../../i18n/locale";
import Liquidity from "../Liquidity";
export interface LedgerSectionProps {
  tab: string;
  data: LiveLedger;
  view: LedgerPresentation;
}
export type LedgerSection = { panels?: ReportPanel[]; content?: ReactNode };
export function riskSection({
  tab,
  data,
  view,
  alerts,
  editLp,
}: LedgerSectionProps & { alerts: boolean; editLp: boolean }): LedgerSection {
  const {
    accountBalances,
    trades,
    openPositions,
    days,
    currencies,
    symbolExposure,
  } = data;
  const { detailTable, table, chart, kpi, metricTotals, aggregate, ranked } =
    view;
  let panels: ReportPanel[] = [],
    content: ReactNode;
  const byGroup = grouped(accountBalances, ["server", "group"], accountFields),
    byServer = grouped(accountBalances, ["server"], accountFields);
  const byStatus = Object.entries(data.queues).map(([status, count]) => ({
    status,
    count,
  }));
  const profitSymbols = grouped(trades, ["symbol"], executionFields);
  const alertRows = data.alertRows,
    alertFields = [
      "occurredAt",
      "ruleName",
      "login",
      "symbol",
      "status",
      "summary",
    ];
  const alertPane = alerts ? (
    detailTable("alerts", alertRows, alertFields)
  ) : (
    <p>{t("没有告警读取权限")}</p>
  );
  if (tab === "概览")
    panels = [
      kpi(
        "权益与余额",
        metricTotals(accountBalances, ["equityUsd", "balanceUsd"]),
        6,
      ),
      kpi(
        "保证金与风险",
        metricTotals(accountBalances, ["marginUsd", "floatingUsd"]),
        6,
      ),
      kpi(
        "账户与持仓",
        [
          ["accounts", accountBalances.length],
          ["positionCount", openPositions.length],
        ],
        6,
      ),
      kpi("盈亏表现", metricTotals(trades, ["pnlUsd", "trades"]), 6),
      panel("alerts", "最近风险异常", alertPane, 6),
      chart("已实现盈亏趋势", days, "period", ["pnlUsd"], 6, true),
      chart("货币敞口", currencies, "asset", ["netUsd"], 6),
      table(
        "LP 资金",
        data.lp,
        ["label", "beginning", "snapshotEquity", "manualCurrent", "pnl"],
        6,
      ),
      chart(
        "品种敞口",
        ranked(symbolExposure, "netNotionalUsd"),
        "symbol",
        ["netNotionalUsd"],
        6,
      ),
      chart(
        "区间成交额前 20 个品种",
        ranked(profitSymbols, "tradeVolumeUsd"),
        "symbol",
        ["tradeVolumeUsd"],
        6,
      ),
      table("服务器明细", byServer, ["server", ...accountFields]),
    ];
  else if (tab.includes("品种敞口"))
    content = aggregate(
      openPositions,
      tab.startsWith("分组") ? ["group", "symbol"] : ["symbol"],
      exposureFields,
    );
  else if (tab.includes("历史"))
    content = aggregate(
      trades,
      tab.startsWith("分组") ? ["group", "period"] : ["period"],
      executionFields,
    );
  else if (tab === "流动性提供商")
    content = <Liquidity editable={editLp} embedded />;
  else if (tab === "风险异常") content = alertPane;
  else if (tab === "处理状态")
    content = alerts ? (
      detailTable(tab, byStatus, ["status", "count"])
    ) : (
      <p>{t("没有告警读取权限")}</p>
    );
  else if (tab === "汇总")
    content = metrics(metricTotals(accountBalances, accountFields));
  else
    content =
      tab === "服务器"
        ? detailTable(tab, byServer, ["server", ...accountFields])
        : detailTable(tab, byGroup, ["server", "group", ...accountFields]);

  return { panels, content };
}
