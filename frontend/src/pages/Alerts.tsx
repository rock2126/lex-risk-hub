import { t, translateAlertSummary } from "../i18n/locale";
import {
  App,
  Button,
  Popconfirm,
  Pagination,
  Space,
  Table,
  Tag,
} from "antd";
import AlertFilters, { readAlertSearch, type AlertSearch } from "../components/AlertFilters";
import { CheckOutlined, CloseOutlined, EyeOutlined } from "@ant-design/icons";
import { useEffect, useState } from "react";
import { messageOf, useResource, write } from "../api/client";
import { saveAlertDecision } from "../api/alerts";
import { apiUrl } from "../api/mode";
import type { AlertRow, Page, Source, RuleSchema } from "../api/types";
import { queues, priorities } from "../catalog";
import AlertDetails from "./AlertDetails";
import { Failure } from "../components/Results";

export default function Alerts({
  editable,
  search,
}: {
  editable: boolean;
  search: string;
}) {
  const [status, setStatus] = useState(() => {
    const value = new URLSearchParams(search).get("status");
    return value === "" || (value && Object.hasOwn(queues, value))
      ? value
      : "pending";
  });
  const [filters, setFilters] = useState(() => readAlertSearch(search));
  const [draft, setDraft] = useState<AlertSearch>(() => ({
    ...filters,
    status: new URLSearchParams(search).has("status") ? status : "",
  }));
  const sources = useResource<Source[]>("/sources/options");
  const rawSchemas = useResource<RuleSchema[]>("/rules/schemas");
  const orderedSchemas = rawSchemas.data
    ?.slice()
    .sort(
      (a, b) =>
        (a.slug === "quote-comparison" ? 6.5 : a.type) -
        (b.slug === "quote-comparison" ? 6.5 : b.type),
    );
  const query = new URLSearchParams({ ...filters, status });
  const counts = (value: string) =>
    value
      ? (list.data?.queues[value] ?? 0)
      : Object.values(list.data?.queues ?? {}).reduce((sum, n) => sum + n, 0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [picked, setPicked] = useState<AlertRow>();
  const [linkClosed, setLinkClosed] = useState(false);
  const link = new URLSearchParams(search);
  const [saving, setSaving] = useState<Record<number, "handled" | "ignored">>(
    {},
  );
  const list = useResource<Page<AlertRow> & { queues: Record<string, number> }>(
    "/alerts?" +
      new URLSearchParams({
        status,
        ...filters,
        page: String(page),
        size: String(size),
      }),
  );
  const linked =
    !linkClosed && link.get("view") === "detail"
      ? list.data?.rows.find((row) => String(row.id) === link.get("alertId"))
      : undefined;
  // Editing a deep link must keep the version originally seen by the reviewer.
  useEffect(() => {
    if (linked && !picked) setPicked(linked);
  }, [linked, picked]);
  const selected = picked;
  function closeDetails() {
    setPicked(undefined);
    setLinkClosed(true);
  }
  useEffect(() => {
    window.addEventListener("risk-alert-created", list.reload);
    return () => window.removeEventListener("risk-alert-created", list.reload);
  }, [list.reload]);
  const { message } = App.useApp();
  async function setStatusFromRow(
    row: AlertRow,
    decision: "handled" | "ignored",
  ) {
    if (saving[row.id]) return;
    setSaving((current) => ({ ...current, [row.id]: decision }));
    try {
      await saveAlertDecision(row, decision);
      message.success(queues[decision]);
      list.invalidate();
    } catch (error) {
      message.error(messageOf(error));
      list.invalidate();
    } finally {
      setSaving((current) => {
        const next = { ...current };
        delete next[row.id];
        return next;
      });
    }
  }
  function apply(next: AlertSearch, nextStatus: string) {
    if (new URLSearchParams({ ...next, status: nextStatus }).toString() === query.toString() && page === 1) list.reload();
    setStatus(nextStatus);
    setFilters(next);
    setPage(1);
  }
  function searchDraft(nextStatus = draft.status || status) {
    const { status: _status, ...inputs } = draft;
    const cleaned = Object.fromEntries(
      Object.entries(inputs).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v),
    );
    apply(cleaned, nextStatus);
  }
  function reset() {
    setDraft({});
    setLinkClosed(true);
    apply({}, "pending");
  }
  function selectQueue(value: string) {
    setDraft((current) => ({ ...current, status: "" }));
    searchDraft(value);
  }
  return (
    <div className="console-alerts">
      <div className="console-heading">
        <h1>{t("告警处理")}</h1>
        <span>{t("查看引擎触发的告警及处理状态")}</span>
      </div>
      <AlertFilters
        values={draft}
        sources={sources.data ?? []}
        rules={orderedSchemas ?? []}
        onChange={(key, value) => setDraft(current => ({ ...current, [key]: value }))}
        onReset={reset}
        onSearch={searchDraft}
      />
      <section className="dashboard-card alert-results">
        <div className="alert-toolbar">
          <div className="alert-queue-tabs" role="group" aria-label={t("告警状态")}>
            {["pending", "viewed", "handled", "ignored", ""].map((value) => (
              <button key={value} type="button" aria-pressed={status === value}
                onClick={() => selectQueue(value)}>
                <strong>{counts(value).toLocaleString()}</strong> {value ? queues[value] : t("全部")}
              </button>
            ))}
          </div>
          <Space wrap>
            <Button size="small" onClick={list.reload}>
              {t("刷新")}
            </Button>
            <Button
              size="small"
              href={apiUrl("/alerts/csv?layout=console&" + query)}
            >
              {t("导出 CSV")}
            </Button>
            {editable && (!status || status === "pending") && (
              <Popconfirm
                title={t("将当前筛选范围内的待处理告警全部标为已读？")}
                onConfirm={async () => {
                  try {
                    const r = await write<{ updated: number }>(
                      "/alerts/mark-viewed?" + query,
                      "POST",
                    );
                    message.success(t("已标记 ") + r.updated + t(" 条"));
                    setPage(1);
                    list.invalidate();
                  } catch (e) {
                    message.error(messageOf(e));
                  }
                }}
              >
                <Button disabled={!counts("pending")}>
                  {t("全部标为已读")}
                </Button>
              </Popconfirm>
            )}
          </Space>
        </div>
        <Failure error={list.error} />
        <Table<AlertRow>
          loading={list.loading}
          pagination={false}
          size="small"
          rowKey="id"
          dataSource={list.data?.rows}
          scroll={{ x: 2980 }}
          columns={[
            { title: t("告警 ID"), dataIndex: "id", width: 96 },
            {
              title: t("产品"),
              dataIndex: "product",
              width: 86,
              render: (v) => (
                <Tag color={v === "HUB" ? "purple" : "blue"}>{v}</Tag>
              ),
            },
            {
              title: t("数据源"),
              dataIndex: "sourceName",
              width: 145,
              render: (v) => v || "—",
            },
            {
              title: t("优先级"),
              dataIndex: "priority",
              width: 88,
              render: (v: string) =>
                v ? (
                  <Tag
                    color={
                      ({
                        critical: "magenta",
                        high: "red",
                        medium: "gold",
                        low: "blue",
                      }[v] as string | undefined) ?? "default"
                    }
                  >
                    {priorities[v] ?? v}
                  </Tag>
                ) : (
                  "—"
                ),
            },
            {
              title: t("规则类型"),
              dataIndex: "ruleTypeName",
              width: 192,
              render: (v, row) =>
                t(
                  orderedSchemas?.find((r) => r.type === row.ruleType)?.nameZh ??
                    v ??
                    "",
                ) || "—",
            },
            {
              title: t("规则名称"),
              dataIndex: "ruleName",
              width: 180,
              ellipsis: true,
            },
            {
              title: t("平台"),
              dataIndex: "platform",
              width: 85,
              render: (v) => (v ? <Tag>{v}</Tag> : "—"),
            },
            {
              title: t("交易账号"),
              dataIndex: "tradeAccount",
              width: 115,
              render: (v) => v || "—",
            },
            ...(
              [
                ["账户名称", "accountName", 145],
                ["账户组", "groupName", 170],
                ["品种", "symbol", 115],
                ["币种", "currency", 72],
                ["数值", "valueText", 170],
                ["摘要", "summary", 280],
                ["触发时间（UTC+0）", "occurredAt", 176],
                ["服务器时间", "serverTime", 176],
                ["服务器时区", "serverZone", 90],
                ["状态", "status", 80],
                ["经办人", "handledBy", 100],
                ["处理时间", "handledAt", 165],
                ["备注", "note", 150],
              ] as const
            ).map(([title, key, width]) => ({
              title: t(title),
              dataIndex: key,
              width,
              ellipsis: true,
              render: (value: string) =>
                key === "status"
                  ? queues[value]
                  : key === "summary"
                    ? translateAlertSummary(value)
                    : (["occurredAt", "serverTime", "handledAt"].includes(key)
                        ? value?.replace("T", " ").slice(0, 19)
                        : value) || "—",
            })),
            {
              title: t("操作"),
              fixed: "right",
              width: editable ? 105 : 48,
              render: (_, row) => (
                <Space size={2}>
                  {editable && (
                    <>
                      <Button
                        size="small"
                        aria-label={t("处理")}
                        title={t("处理")}
                        icon={<CheckOutlined />}
                        disabled={!!saving[row.id]}
                        loading={saving[row.id] === "handled"}
                        onClick={() => setStatusFromRow(row, "handled")}
                      />
                      <Button
                        size="small"
                        aria-label={t("忽略")}
                        title={t("忽略")}
                        icon={<CloseOutlined />}
                        disabled={!!saving[row.id]}
                        loading={saving[row.id] === "ignored"}
                        onClick={() => setStatusFromRow(row, "ignored")}
                      />
                    </>
                  )}
                  <Button
                    size="small"
                    aria-label={t("详情")}
                    title={t("详情")}
                    icon={<EyeOutlined />}
                    disabled={!!saving[row.id]}
                    onClick={() => setPicked(row)}
                  />
                </Space>
              ),
            },
          ]}
        />
        <Pagination
          className="pager"
          current={page}
          pageSize={size}
          total={list.data?.total || 0}
          onChange={(p, s) => {
            setPage(s === size ? p : 1);
            setSize(s);
          }}
          showSizeChanger
        />
      </section>
      {selected && (
        <AlertDetails
          key={selected.id}
          row={selected}
          editable={editable}
          schema={orderedSchemas?.find((s) => s.type === selected.ruleType)}
          close={closeDetails}
          conflict={list.invalidate}
          saved={() => {
            closeDetails();
            list.invalidate();
          }}
        />
      )}
    </div>
  );
}
