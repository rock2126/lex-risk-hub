import {
  Button,
  Descriptions,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
} from "antd";
import { NavigationIcon } from "../components/NavigationIcon";
import { useState } from "react";
import { useResource } from "../api/client";
import type { AlertRow, Page, Source, RuleSchema } from "../api/types";
import { queues } from "../catalog";
import { Failure } from "../components/Results";
import { language, t } from "../i18n/locale";
import "./tradingAccounts.css";

interface Account {
  dataSourceId: number;
  dataSourceName: string;
  platform: string;
  login: string;
  name?: string;
  groupName?: string;
  country?: string;
  currency?: string;
  status?: string;
  balance?: number;
  equity?: number;
  credit?: number;
  floating?: number;
  marginLevel?: number;
  updatedAt?: string;
  alertCount: number;
}
interface Filters {
  source?: number;
  platform?: string;
  keyword?: string;
}
const number = (v: number | undefined, suffix = "") =>
  v == null
    ? "—"
    : Number(v).toLocaleString(language, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }) + suffix;
const time = (v?: string) => v?.replace("T", " ").slice(0, 19) || "—";

function AccountDetails({
  account: a,
  close,
  canSeeAlerts,
}: {
  account: Account;
  close: () => void;
  canSeeAlerts: boolean;
}) {
  const query = new URLSearchParams({
    source: String(a.dataSourceId),
    login: a.login,
    status: "",
  });
  const history = useResource<{
    rows: AlertRow[];
    queues: Record<string, number>;
    snapshot?: boolean;
  }>(canSeeAlerts ? `/alerts/accounts/${a.dataSourceId}/${a.login}` : null);
  const schemas = useResource<RuleSchema[]>(
    canSeeAlerts ? "/rules/schemas" : null,
  );
  const money = (v?: number) => number(v, a.currency ? " " + a.currency : "");
  const fields: [string, string | number | undefined][] = [
    ["账户 ID", a.login],
    ["账户名称", a.name],
    ["数据源", a.dataSourceName + " (" + a.platform + ")"],
    ["账户组", a.groupName],
    ["币种", a.currency],
    ["国家", a.country],
    [
      "账户状态",
      a.status === "enabled" ? t("已启用") : a.status === "disabled" ? t("已停用") : a.status,
    ],
    ["余额", money(a.balance)],
    ["信用额", money(a.credit)],
    ["净值", money(a.equity)],
    ["浮动盈亏", money(a.floating)],
    ["预付款比例", number(a.marginLevel, "%")],
    ["缓存更新时间", time(a.updatedAt)],
  ];
  if (canSeeAlerts)
    fields.push([
      "待处理告警",
      history.data?.queues.pending ?? (history.data ? 0 : undefined),
    ]);
  return (
    <Modal
      open
      title={t("账户详情") + " · " + a.login}
      width={960}
      onCancel={close}
      footer={<Button onClick={close}>{t("关闭")}</Button>}
      className="account-dialog"
    >
      <h3>{t("基本信息")}</h3>
      <Descriptions
        size="small"
        bordered
        column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }}
        items={fields.map(([label, v]) => ({
          key: label,
          label: t(label),
          children: v === "" || v == null ? "—" : v,
        }))}
      />
      {canSeeAlerts && (
        <section>
          <div className="account-alert-heading">
            <h3>
              {t("最近告警")}
              {history.data?.snapshot && <small> · {t("账户快照")}</small>}
            </h3>
            <a href={"#/alerts?" + query}>{t("查看全部告警")}</a>
          </div>
          <Failure error={history.error} retry={history.reload} />
          <Table<AlertRow>
            rowKey="id"
            size="small"
            loading={history.loading}
            dataSource={history.data?.rows}
            pagination={false}
            scroll={{ x: 850 }}
            columns={[
              {
                title: t("告警 ID"),
                dataIndex: "id",
                render: (id: number) =>
                  history.data?.snapshot ? (
                    id
                  ) : (
                    <a href={"#/alerts?" + query + "&view=detail&alertId=" + id}>{id}</a>
                  ),
              },
              {
                title: t("规则类型"),
                render: (_, r) => {
                  const s = schemas.data?.find((s) => s.type === r.ruleType);
                  return s
                    ? language === "en"
                      ? s.nameEn
                      : s.nameZh
                    : r.ruleTypeName || "—";
                },
              },
              { title: t("品种"), dataIndex: "symbol" },
              { title: t("数值"), dataIndex: "valueText" },
              {
                title: t("触发时间（UTC+0）"),
                dataIndex: "occurredAt",
                render: time,
              },
              {
                title: t("服务器时间"),
                render: (_, r) =>
                  [time(r.serverTime), r.serverZone].filter(Boolean).join(" "),
              },
              {
                title: t("状态"),
                dataIndex: "status",
                render: (v) => queues[v],
              },
            ]}
          />
        </section>
      )}
    </Modal>
  );
}
export default function TradingAccounts({
  canSeeAlerts,
}: {
  canSeeAlerts: boolean;
}) {
  const sources = useResource<Source[]>("/sources/options");
  const [form] = Form.useForm<Filters>();
  const [filters, setFilters] = useState<Filters>({});
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [account, setAccount] = useState<Account>();
  const q = new URLSearchParams({ page: String(page), size: String(size) });
  if (filters.source) q.set("source", String(filters.source));
  if (filters.platform) q.set("platform", filters.platform);
  if (filters.keyword?.trim()) q.set("keyword", filters.keyword.trim());
  const list = useResource<Page<Account> & { alerts: number }>(
    "/reports/trading-accounts?" + q,
  );
  function apply(f: Filters) {
    setPage(1);
    setFilters(f);
  }
  return (
    <div className="trading-accounts">
      <div className="console-heading">
        <h1>{t("交易账户")}</h1>
        <span>{t("引擎缓存的经纪商账户及其告警")}</span>
      </div>
      <div className="account-metrics">
        {(
          [
            ["账户总数", list.data?.total, "来自引擎缓存", "accounts"],
            ["告警总数", list.data?.alerts, "下方账户产生的告警", "alerts"],
          ] as const
        ).map(([label, v, caption, route]) => (
          <section className="panel" key={label}>
            <span>
              <NavigationIcon route={route} />{" "}
              {t(label)}
            </span>
            <strong>{v?.toLocaleString(language) ?? "—"}</strong>
            <small>{t(caption)}</small>
          </section>
        ))}
      </div>
      <Form
        className="panel account-filters"
        layout="vertical"
        form={form}
        initialValues={{ source: 0, platform: "" }}
        onFinish={apply}
      >
        <Form.Item name="source" label={t("数据源")}>
          <Select
            aria-label={t("数据源")}
            options={[{ value: 0, label: t("全部") }, ...(sources.data ?? []).map((s) => ({
              value: s.id,
              label: s.name + " (" + s.platform + ")",
            }))]}
          />
        </Form.Item>
        <Form.Item name="platform" label={t("平台")}>
          <Select
            aria-label={t("平台")}
            options={[{ value: "", label: " " }, ...Array.from(
              new Set(sources.data?.map((s) => s.platform))).sort().map((value) => ({ value }))]}
          />
        </Form.Item>
        <Form.Item name="keyword" label={t("账号 / 姓名 / 组")}>
          <Input allowClear />
        </Form.Item>
        <Space>
          <Button
            onClick={() => {
              form.resetFields();
              apply({});
            }}
          >
            {t("重置")}
          </Button>
          <Button type="primary" htmlType="submit">
            {t("查询")}
          </Button>
        </Space>
      </Form>
      <Failure error={sources.error || list.error} retry={list.reload} />
      <Table<Account>
        size="small"
        rowKey={(r) => r.dataSourceId + "-" + r.login}
        scroll={{ x: 1100 }}
        loading={list.loading}
        dataSource={list.data?.rows}
        pagination={{
          current: page,
          pageSize: size,
          total: list.data?.total || 0,
          showSizeChanger: true,
          onChange: (n, s) => {
            setPage(s === size ? n : 1);
            setSize(s);
          },
        }}
        columns={[
          {
            title: t("账户 ID"),
            dataIndex: "login",
            render: (_, r) => (
              <div>
                <strong>{r.login}</strong>
                <small className="account-name">{r.name}</small>
              </div>
            ),
          },
          { title: t("数据源"), dataIndex: "dataSourceName" },
          {
            title: t("平台"),
            dataIndex: "platform",
            render: (v) => <Tag>{v}</Tag>,
          },
          { title: t("账户组"), dataIndex: "groupName" },
          { title: t("币种"), dataIndex: "currency" },
          { title: t("余额"), dataIndex: "balance", render: (v) => number(v) },
          { title: t("净值"), dataIndex: "equity", render: (v) => number(v) },
          {
            title: t("预付款比例"),
            dataIndex: "marginLevel",
            render: (v) => number(v, "%"),
          },
          { title: t("告警数"), dataIndex: "alertCount" },
          {
            title: t("操作"),
            width: 76,
            fixed: "right",
            render: (_, r) => (
              <Button size="small" onClick={() => setAccount(r)}>
                {t("查看")}
              </Button>
            ),
          },
        ]}
      />
      {account && (
        <AccountDetails
          account={account}
          canSeeAlerts={canSeeAlerts}
          close={() => setAccount(undefined)}
        />
      )}
    </div>
  );
}
