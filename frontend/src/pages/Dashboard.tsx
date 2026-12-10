import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Badge, Button, Empty, Input, Spin, Table, Tag } from "antd";
import { usePolicy } from "../api/policy";
import { useResource } from "../api/client";
import type { Overview, RuleSchema } from "../api/types";
import { queues } from "../catalog";
import { Failure } from "../components/Results";
import { t } from "../i18n/locale";
import "./dashboard.css";

const Chart = lazy(() => import("./DashboardCharts"));
const statusColors: Record<string, string> = {
  pending: "#f59e0b",
  viewed: "#508bff",
  handled: "#22c55e",
  ignored: "#94a3b8",
};
type Period = Overview["period"];

function trendDays(data: Overview) {
  const byDay = new Map(data.trend.map((point) => [point.day, point.total]));
  const first = Date.parse(data.period.from);
  const last = Date.parse(data.period.to);
  const day = 86_400_000;
  if (
    !Number.isFinite(first) ||
    !Number.isFinite(last) ||
    last - first > 366 * day
  )
    return [...data.trend].reverse();
  const points = [];
  for (let time = first; time <= last; time += day) {
    const date = new Date(time).toISOString().slice(0, 10);
    points.push({ day: date, total: byDay.get(date) ?? 0 });
  }
  return points;
}

export default function Dashboard({
  openAlerts = false,
}: {
  openAlerts?: boolean;
}) {
  const [draft, setDraft] = useState<Period>();
  const [range, setRange] = useState("week=true");
  const resource = useResource<Overview>("/dashboard?" + range);
  const policy = usePolicy();
  useEffect(() => {
    if (!policy?.refreshSec) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) resource.reload();
    }, policy.refreshSec * 1000);
    return () => clearInterval(timer);
  }, [policy?.refreshSec, resource.reload]);
  const schema = useResource<RuleSchema[]>("/rules/schemas");
  const data = resource.data;
  const dates = draft ?? data?.period ?? { from: "", to: "" };
  const counts = Object.fromEntries(
    (data?.queues ?? []).map((q) => [q.status, q.total]),
  );
  const points = useMemo(() => {
    const link = (params: Record<string, string>) =>
      openAlerts
        ? "#/alerts?" + new URLSearchParams({ ...params, status: "" })
        : undefined;
    const ruleNames = new Map(schema.data?.map((r) => [r.type, t(r.nameZh)]));
    return {
      trend: data
        ? trendDays(data).map((p) => ({
            label: p.day,
            total: p.total,
            href: link({ from: p.day, to: p.day }),
          }))
        : [],
      distribution: (data?.distribution ?? []).map((p) => ({
        label: ruleNames.get(p.ruleType ?? -1) ?? p.ruleTypeName ?? t("其他"),
        total: p.total,
        href:
          p.ruleType == null
            ? undefined
            : link({ ...data!.period, ruleType: String(p.ruleType) }),
      })),
    };
  }, [data, schema.data, openAlerts]);
  function apply(event: React.FormEvent) {
    event.preventDefault();
    const next = new URLSearchParams(dates).toString();
    if (range === next) resource.reload();
    else setRange(next);
  }
  const metrics = [
    [t("今日告警"), data?.activity.todayAlerts.toLocaleString()],
    [t("活跃规则"), data?.rules.toLocaleString()],
    [t("告警账户数"), data?.activity.alertedAccounts.toLocaleString()],
    [
      t("告警处理率"),
      data && (data.activity.resolutionRate * 100).toFixed(1) + "%",
    ],
  ];
  return (
    <div className="console-dashboard">
      <div className="console-heading">
        <h1>{t("总览")}</h1>
        <span>{t("各数据源的告警概况")}</span>
      </div>
      <Failure error={resource.error} retry={resource.reload} />
      <div className="dashboard-metrics">
        {metrics.map(([label, value], i) => (
          <section className="dashboard-card dashboard-stat" key={label}>
            <strong>{value ?? "—"}</strong>
            <span className="stat-label">{label}</span>
            {i === 3 && (
              <small>
                {t("（已处理 + 已忽略）/ 全部")} ·{" "}
                {["pending", "handled", "ignored"]
                  .map(
                    (k) => queues[k] + " " + (counts[k] ?? 0).toLocaleString(),
                  )
                  .join(" / ")}
              </small>
            )}
          </section>
        ))}
      </div>
      <div className="dashboard-charts">
        <section className="dashboard-card">
          <div className="dashboard-panel-head">
            <h2>
              {t("告警趋势")} <Tag color="red">{t("全局视图")}</Tag>
            </h2>
            <form onSubmit={apply} className="dashboard-range">
              <Input
                type="date"
                required
                value={dates.from}
                max={dates.to || undefined}
                aria-label={t("UTC 起始日")}
                onChange={(e) => setDraft({ ...dates, from: e.target.value })}
              />
              <span>–</span>
              <Input
                type="date"
                required
                value={dates.to}
                min={dates.from || undefined}
                aria-label={t("UTC 截止日")}
                onChange={(e) => setDraft({ ...dates, to: e.target.value })}
              />
              <Button size="small" htmlType="submit">
                {t("刷新")}
              </Button>
            </form>
          </div>
          <div className="dashboard-plot">
            <Suspense fallback={<Spin />}>
              <Chart kind="trend" points={points.trend} />
            </Suspense>
          </div>
        </section>
        <section className="dashboard-card">
          <div className="dashboard-panel-head">
            <h2>{t("规则触发分布")}</h2>
            <span>
              {data?.period.from} ~ {data?.period.to}
            </span>
          </div>
          <div className="dashboard-plot">
            {points.distribution.length ? (
              <Suspense fallback={<Spin />}>
                <Chart kind="distribution" points={points.distribution} />
              </Suspense>
            ) : (
              <Empty description={t("尚无触发记录")} />
            )}
          </div>
        </section>
      </div>
      <section className="dashboard-card latest-alerts">
        <div className="dashboard-panel-head">
          <h2>{t("最新告警")}</h2>
          {openAlerts && (
            <Button href="#/alerts?status=" type="primary" size="small">
              {t("查看全部")}
            </Button>
          )}
        </div>
        <Table
          size="small"
          rowKey="id"
          loading={resource.loading}
          dataSource={data?.latest}
          pagination={false}
          scroll={{ x: 900 }}
          columns={[
            {
              title: t("告警 ID"),
              dataIndex: "id",
              render: (id) =>
                openAlerts ? (
                  <a href={"#/alerts?status=&view=detail&alertId=" + id}>{id}</a>
                ) : (
                  id
                ),
            },
            {
              title: t("数据源"),
              dataIndex: "sourceName",
              render: (v) => v || "—",
            },
            {
              title: t("规则类型"),
              dataIndex: "ruleTypeName",
              render: (value, row) =>
                t(
                  schema.data?.find((s) => s.type === row.ruleType)?.nameZh ??
                    value ??
                    "",
                ) || "—",
            },
            {
              title: t("交易账号"),
              dataIndex: "tradeAccount",
              render: (v) => v || "—",
            },
            { title: t("品种"), dataIndex: "symbol", render: (v) => v || "—" },
            { title: t("数值"), dataIndex: "valueText", ellipsis: true },
            {
              title: t("触发时间（UTC+0）"),
              dataIndex: "occurredAt",
              render: (v) => v?.replace("T", " ").slice(0, 19),
            },
            {
              title: t("状态"),
              dataIndex: "status",
              render: (v) => (
                <Badge color={statusColors[v]} text={queues[v] || v} />
              ),
            },
          ]}
        />
      </section>
    </div>
  );
}
