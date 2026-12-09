import { Table } from "antd";
import { useEffect } from "react";
import { useResource } from "../api/client";
import type { AlertRow, Page } from "../api/types";
import { Failure } from "../components/Results";
import { t, translateAlertSummary } from "../i18n/locale";

export default function RuleRecentAlerts({
  type,
  source,
}: {
  type: number;
  source?: number;
}) {
  const filters = new URLSearchParams({ status: "", ruleType: String(type) });
  if (source) filters.set("source", String(source));
  const href = "#/alerts?" + filters;
  const list = useResource<Page<AlertRow>>(
    "/alerts?" + filters + "&page=1&size=8",
  );
  useEffect(() => {
    window.addEventListener("risk-alert-created", list.reload);
    return () => window.removeEventListener("risk-alert-created", list.reload);
  }, [list.reload]);
  return (
    <section className="panel rule-recent">
      <div className="rule-card-heading">
        <h2>{t("最近告警")}</h2>
        <a href={href}>{t("查看全部告警")}</a>
      </div>
      <Failure error={list.error} retry={list.reload} />
      <Table<AlertRow>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: 1280 }}
        dataSource={list.data?.rows}
        loading={list.loading}
        columns={[
          {
            title: t("告警 ID"),
            dataIndex: "id",
            render: (id: number) => <a href={href + "&view=detail&alertId=" + id}>{id}</a>,
          },
          ...(
            [
              ["数据源", "sourceName"],
              ["规则名称", "ruleName"],
              ["交易账号", "tradeAccount"],
              ["账户名称", "accountName"],
              ["账户组", "groupName"],
              ["品种", "symbol"],
              ["数值", "valueText"],
              ["摘要", "summary"],
              ["触发时间（UTC+0）", "occurredAt"],
              ["服务器时间", "serverTime"],
            ] as const
          ).map(([label, key]) => ({
            title: t(label),
            dataIndex: key,
            render: (value?: string) =>
              key === "summary"
                ? translateAlertSummary(value ?? "")
                : (key === "occurredAt" || key === "serverTime"
                    ? value?.replace("T", " ").slice(0, 19)
                    : value) || "—",
          })),
        ]}
      />
    </section>
  );
}
