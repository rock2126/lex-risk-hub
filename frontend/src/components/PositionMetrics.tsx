import { t } from "../i18n/locale";
import { Statistic } from "antd";
export default function PositionMetrics({
  dataset,
  stats,
  loading,
}: {
  dataset: string;
  stats?: { trades: number; lots: number; pnlUsd: number };
  loading: boolean;
}) {
  return (
    <>
      <div className="metrics">
        <div className="metric">
          <Statistic
            loading={loading}
            title={dataset === "hub-open" ? t("当前持仓") : t("平仓笔数")}
            value={stats?.trades ?? "—"}
          />
        </div>
        <div className="metric">
          <Statistic
            loading={loading}
            title={t("总手数")}
            value={stats?.lots ?? "—"}
          />
        </div>
        <div className="metric">
          <Statistic
            loading={loading}
            title={
              dataset === "hub-open"
                ? t("浮动盈亏（客户，USD）")
                : t("含费用净盈亏（客户，USD）")
            }
            value={stats?.pnlUsd ?? "—"}
            precision={2}
          />
        </div>
      </div>
    </>
  );
}
