import { App, Button, Descriptions, Input, Modal, Space, Spin } from "antd";
import { useState } from "react";
import {
  saveAlertDecision,
  type AlertDecision as Decision,
} from "../api/alerts";
import { ApiError, messageOf, useResource } from "../api/client";
import type { AlertRow, Row, RuleSchema } from "../api/types";
import { priorities, queues } from "../catalog";
import { Failure } from "../components/Results";
import { language, t, translateAlertSummary } from "../i18n/locale";
import { label } from "../labels";
import "./alertDetails.css";

const statusLabels: Record<Decision, string> = {
  viewed: t("标记已读"),
  ignored: t("忽略"),
  handled: t("标记已处理"),
};
const evidenceLabels: Record<string, string> = {
  type: "规则类型",
  name: "名称",
  group: "账户组",
  login: "交易账号",
  symbol: "品种",
  timeUtc: "触发时间（UTC+0）",
  params: "规则参数",
  scopeGroups: "账户组",
  scopeLogins: "交易账号",
  scopeSymbols: "品种",
  scopeCurrencies: "货币",
  dataSourceId: "数据源 ID",
  priority: "优先级",
  enabled: "启用",
  maxRemindCount: "最大提醒次数",
  resetOnValueChange: "指标变化时重置提醒计数",
  reportIntervalSec: "提醒间隔（秒）",
  id: "Hub 告警 ID",
  alertType: "告警类型",
  lpKey: "LP / 标识",
  thresholdVal: "阈值",
  actualVal: "实际值",
  detail: "详情",
  firedAtUtc: "触发时间（UTC+0）",
  status: "Hub 侧状态",
  ackedBy: "确认人",
  ackedAt: "确认时间",
};
function object(value: unknown): Row {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Row)
    : {};
}
function timestamp(value?: string) {
  return value?.replace("T", " ").slice(0, 19) || "—";
}
function EvidenceValue({
  value,
  schema,
}: {
  value: unknown;
  schema?: RuleSchema;
}) {
  if (Array.isArray(value)) {
    if (!value.length) return "—";
    return (
      <ul>
        {value.map((item, i) => (
          <li key={i}>
            <EvidenceValue value={item} schema={schema} />
          </li>
        ))}
      </ul>
    );
  }
  if (value && typeof value === "object") {
    return (
      <dl className="alert-evidence">
        {Object.entries(value).map(([key, item]) => {
          const field = schema?.fields.find((f) => f.key === key);
          const caption = field
            ? language === "en"
              ? field.labelEn
              : field.labelZh
            : evidenceLabels[key]
              ? t(evidenceLabels[key])
              : label(key);
          return (
            <div key={key}>
              <dt>{caption}</dt>
              <dd>
                <EvidenceValue value={item} schema={schema} />
              </dd>
            </div>
          );
        })}
      </dl>
    );
  }
  if (typeof value === "boolean") return value ? t("是") : t("否");
  return value == null || value === "" ? "—" : String(value);
}

interface Props {
  row: AlertRow;
  editable: boolean;
  schema?: RuleSchema;
  close: () => void;
  conflict: () => void;
  saved: () => void;
}
export default function AlertDetails({
  row,
  editable,
  schema,
  close,
  conflict,
  saved,
}: Props) {
  const [note, setNote] = useState(row.note || "");
  const [busy, setBusy] = useState<Decision>();
  const [stale, setStale] = useState(false);
  const [error, setError] = useState("");
  const { message } = App.useApp();
  const evidence = useResource<Row>("/alerts/" + row.id);
  const data = evidence.data || {};
  const archived = object(data.alert);
  const hub = row.product === "HUB";
  async function decide(status: Decision) {
    setError("");
    setBusy(status);
    try {
      await saveAlertDecision(row, status, note);
      message.success(t("处置已保存"));
      saved();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setStale(true);
        conflict();
      }
      setError(messageOf(e));
    } finally {
      setBusy(undefined);
    }
  }
  const basic: [string, unknown][] = [
    ["告警 ID", row.id],
    ["产品", row.product],
    ...(hub
      ? []
      : [
          [
            "数据源",
            [row.sourceName, row.platform].filter(Boolean).join(" · "),
          ] as [string, unknown],
        ]),
    [
      "规则类型",
      schema
        ? language === "en"
          ? schema.nameEn
          : schema.nameZh
        : row.ruleTypeName || archived.hubAlertType,
    ],
    ["规则名称", row.ruleName],
    ...(!hub
      ? ([
          ["优先级", priorities[row.priority]],
          ["交易账号", row.tradeAccount || row.login],
          ["账户名称", row.accountName],
          ["账户组", row.groupName],
          ["币种", row.currency],
        ] as [string, unknown][])
      : []),
    ["品种", row.symbol],
    ["触发维度", data.dimension ?? archived.dimensionKey],
    ["数值", row.valueText || data.metric],
    ["摘要", translateAlertSummary(row.summary)],
    ["触发时间（UTC+0）", timestamp(row.occurredAt)],
    [
      "服务器时间",
      [timestamp(row.serverTime), row.serverZone].filter(Boolean).join(" "),
    ],
    ["状态", queues[row.status]],
    ["经办人", row.handledBy],
    ["处理时间", timestamp(row.handledAt)],
    ["备注", row.note],
  ];
  const sections: [string, unknown][] = hub
    ? [["LP 告警", object(data.detail).hub]]
    : [
        ["触发规则快照", data.ruleSnapshot ?? data.rule],
        ["触发时规则版本", data.ruleVersion],
        ["关联交易记录", data.event],
        ["汇率证据", data.fx],
      ];
  const decisions: Decision[] = ["viewed", "ignored", "handled"];
  return (
    <Modal
      open
      width={840}
      className="alert-detail-dialog"
      title={t("告警详情") + " · #" + row.id}
      onCancel={() => {
        if (!busy) close();
      }}
      footer={
        <Space wrap>
          <Button onClick={close} disabled={!!busy}>
            {t("关闭")}
          </Button>
          {editable &&
            decisions.map((status) => (
              <Button
                key={status}
                loading={busy === status}
                disabled={stale || (!!busy && busy !== status)}
                type={status === "handled" ? "primary" : "default"}
                onClick={() => decide(status)}
              >
                {statusLabels[status]}
              </Button>
            ))}
        </Space>
      }
    >
      <>
        <h3>{t("基本信息")}</h3>
        <Descriptions
          column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }}
          size="small"
          bordered
          items={basic.map(([caption, value]) => ({
            key: caption,
            label: t(caption),
            children: <EvidenceValue value={value} />,
          }))}
        />
        <Failure error={evidence.error} retry={evidence.reload} />
        {evidence.loading && <Spin />}
        {sections
          .filter(([, value]) => value != null)
          .map(([caption, value]) => (
            <section key={caption}>
              <h3>{t(caption)}</h3>
              <EvidenceValue value={value} schema={schema} />
            </section>
          ))}
      </>
      {editable && (
        <section>
          <h3>{t("处理此告警")}</h3>
          <Input.TextArea
            rows={3}
            aria-label={t("处理备注")}
            placeholder={t("处理备注")}
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </section>
      )}
      <Failure error={error} />
    </Modal>
  );
}
