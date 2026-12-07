import {
  WalletOutlined,
  SafetyOutlined,
  FundOutlined,
  BarChartOutlined,
} from "@ant-design/icons";
import { RiskMetricCard, numeric, type RiskMetric } from "./RiskMetricCard";
import { t } from "../../i18n/locale";
import type { Row } from "../../api/types";

export function riskIndicatorPanels(
  row: Row,
  history: Row[],
  scoped: boolean,
  actual?: number,
  base?: Row,
) {
  const v = (key: string) => numeric(row[key]);
  const equity = v("equity"),
    credit = v("credit"),
    bookA = v("abBookA");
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
            v("netEquity") ??
            (equity !== undefined && credit !== undefined
              ? equity - credit
              : undefined),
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
            !scoped && actual !== undefined && bookA !== undefined
              ? -(actual + bookA)
              : undefined,
          note: t("≈ 点差/滑点等对冲成本"),
        },
      ],
    },
  ];
  return groups.map((group, i) => ({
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
            history={history}
          />
        ))}
      </div>
    ),
  }));
}
