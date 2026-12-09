import {
  App,
  Form,
  Popconfirm,
  InputNumber,
  Button,
  Checkbox,
  Input,
  Modal,
  Select,
  Space,
  Tabs,
  Table,
} from "antd";
import { dataMode } from "../../api/mode";
import { useState } from "react";
import { useResource, write, messageOf } from "../../api/client";
import type { Row } from "../../api/types";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import Routing from "../admin/Routing";
import { groupBook } from "./dealerFilters";
import { DealerTable, downloadTable, type Columns } from "./dealerTable";
import { reportNumber } from "./reportNumbers";
import "./dealerRisk.css";

const base = "/reports/dealer-capture?name=";
const labels: Record<string, string> = {
  group_change: "账户改组",
  transfer_event: "带仓转事件",
  stp_log: "STP Logs",
  create: "新增",
  update: "修改",
  delete: "删除",
  change: "改组",
  manual: "手工",
  A2B: "A → B",
  B2A: "B → A",
};
const readable = (value: unknown) =>
  t(labels[String(value)] ?? String(value ?? "—"));
const percent = (value: unknown) =>
  value == null ? "—" : Number((Number(value) * 100).toFixed(2)) + "%";
const logs: Columns = [
  ["id", "ID"],
  ["scope", "Scope"],
  ["share", "A %"],
  ["window", "生效窗口"],
  ["origin", "来源"],
  ["note", "备注"],
  ["createdBy", "操作人"],
];
const events: Columns = [
  ["eventTime", "时间 T"],
  ["scope", "Scope"],
  ["dir", "方向"],
  ["transferredLots", "手数"],
  ["share", "转后 A%"],
  ["anchorFloatingUsd", "锚点浮动（USD）"],
  ["anchorSource", "锚点来源"],
  ["note", "备注"],
  ["createdBy", "操作人"],
];
const recon: Columns = [
  ["tradeDate", "交易日"],
  ["aInterval", "A 区间盈亏"],
  ["aRealised", "A 已实现"],
  ["lpPnl", "Σ LP 盈亏"],
  ["residual", "残差（≈ −LP 成本）"],
];
const demoDayColumns: Columns = [
  ...recon,
  ["detailIntervalUsd", "A 明细合计"],
  ["detailDifferenceUsd", "明细减汇总（USD）"],
];

function reconcileDemoDays(summary: Row[], details: Row[]) {
  const centsByDay = new Map<string, number | null>();
  for (const row of details) {
    if (row.book !== "A") continue;
    const day = String(row.tradeDate);
    const cents = centsByDay.get(day);
    const amount = row.intervalPnlUsd;
    centsByDay.set(
      day,
      cents === null || typeof amount !== "number"
        ? null
        : (cents ?? 0) + Math.round(amount * 100),
    );
  }

  return summary.map((row) => {
    const cents = centsByDay.get(String(row.tradeDate));
    return {
      ...row,
      detailIntervalUsd: cents == null ? null : cents / 100,
      detailDifferenceUsd:
        cents == null || typeof row.aInterval !== "number"
          ? null
          : (cents - Math.round(row.aInterval * 100)) / 100,
    };
  });
}

const attribution: Columns = [
  ["tradeDate", "交易日"],
  ["server", "服务器"],
  ["book", "Book"],
  ["coreSymbol", "Core 品种"],
  ["realisedUsd", "已实现"],
  ["intervalPnlUsd", "区间盈亏"],
  ["lots", "手数"],
];
const closedDealColumns: Columns = [
  ["trades", "平仓笔数"],
  ["lots", "平仓手数"],
  ["clientPnlUsd", "客户已实现净盈亏（USD）"],
];
const liveDayColumns: Columns = [
  recon[0],
  ...closedDealColumns,
  ...recon.slice(1),
];
const liveSymbolColumns: Columns = [
  recon[0],
  ["server", "服务器"],
  ["symbol", "品种"],
  ...closedDealColumns,
];
const positions: Columns = [
  ["ticket", "Ticket"],
  ["symbol", "品种"],
  ["direction", "类型"],
  ["lots", "手数"],
  ["openTime", "开仓时间"],
  ["priceOpen", "开仓价"],
  ["priceCurrent", "当前价"],
  ["sl", "S/L"],
  ["tp", "T/P"],
  ["swap", "Swap"],
  ["profit", "持仓浮动盈亏"],
  ["profitUsd", "持仓浮动USD"],
  ["currency", "币种"],
  ["comment", "备注"],
];
const thresholds: Columns = [
  ["alertKey", "阈值项"],
  ["threshold", "数值"],
  ["note", "备注"],
];
type Capture = { rows: Row[]; headers?: string[]; lastRebuiltAt?: string };
function exportButton(name: string, cols: Columns, rows: Row[]) {
  return (
    <Button
      disabled={!rows.length}
      onClick={() => downloadTable(name, cols, rows)}
    >
      ⬇ {t("导出 CSV")}
    </Button>
  );
}
function ReportBlock({
  title,
  children,
  actions,
}: {
  title: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <section className="panel routing-block">
      <div className="routing-heading">
        <h2>{t(title)}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}
function historyRows(rows: Row[], carry: boolean) {
  return rows.map((r) => ({
    ...r,
    scope:
      [r.server, r.login, r.groupPattern, r.securityPattern, r.symbolPattern]
        .filter(Boolean)
        .join(" · ") || t("全部"),
    share: percent(carry ? r.fractionAfter : r.fractionA),
    window: String(r.effectiveFrom) + " → " + (r.effectiveTo ?? "∞"),
    dir: readable(r.direction),
    origin: readable(r.source),
  }));
}
const shortDate = (day: string, n: number) => {
  if (!day) return "";
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
};
function DateFields({
  from,
  to,
  change,
}: {
  from: string;
  to: string;
  change: (from: string, to: string) => void;
}) {
  return (
    <>
      <label>
        {t("开始时间")}
        <input
          type="date"
          value={from}
          max={to}
          onChange={(e) => change(e.target.value, to)}
        />
      </label>
      <label>
        {t("结束时间")}
        <input
          type="date"
          value={to}
          min={from}
          onChange={(e) => change(from, e.target.value)}
        />
      </label>
    </>
  );
}
function ReconView({ today }: { today: string }) {
  const live = dataMode() === "live";
  const summary = useResource<Capture>(live ? null : base + "ab-recon");
  const attributionRows = useResource<Row[]>(live ? null : base + "ab-daily");
  const [submitted, setQ] = useState<string[]>(),
    [edit, setDraft] = useState<string[]>();
  const q = submitted ?? [shortDate(today, 29), today],
    draft = edit ?? q;
  const sliced = (rows: Row[]) =>
    rows.filter(
      (r) => String(r.tradeDate) >= q[0] && String(r.tradeDate) <= q[1],
    );
  const mt5 = useResource<Row[]>(
    live && q[0] && q[1]
      ? "/mt5/dealer/reconciliation?" +
          new URLSearchParams({ from: q[0], to: q[1] })
      : null,
  );
  const days = live
    ? (mt5.data ?? []).filter((row) => Number(row.dayTotal) === 1)
    : reconcileDemoDays(
        sliced(summary.data?.rows ?? []),
        attributionRows.data ?? [],
      );
  const detail = live
    ? (mt5.data ?? []).filter((row) => Number(row.dayTotal) === 0)
    : sliced(attributionRows.data ?? []);
  const rebuilt = summary.data?.lastRebuiltAt;
  function query(range: string[]) {
    if (!range[0] || !range[1] || range[0] > range[1]) return;
    if (live && range[0] === q[0] && range[1] === q[1]) mt5.reload();
    if (!live) {
      summary.reload();
      attributionRows.reload();
    }
    setQ(range);
  }
  return (
    <>
      <form
        className="panel balance-filters recon-filters"
        onSubmit={(e) => {
          e.preventDefault();
          query(draft);
        }}
      >
        <div className="balance-filter-line">
          <DateFields
            from={draft[0]}
            to={draft[1]}
            change={(f, t) => setDraft([f, t])}
          />
          <Button
            type="primary"
            htmlType="submit"
            disabled={!draft[0] || !draft[1] || draft[0] > draft[1]}
          >
            {t("查询")}
          </Button>
          {[7, 30].map((n) => (
            <Button
              key={n}
              onClick={() => {
                const v = [shortDate(today, n - 1), today];
                setDraft(v);
                query(v);
              }}
            >
              {t(n === 7 ? "近 7 天" : "近 30 天")}
            </Button>
          ))}
          <small className="recon-rebuilt">
            {t("最近重算于")}{" "}
            {rebuilt ? rebuilt.slice(0, 19).replace("T", " ") : "—"}
          </small>
        </div>
        <p>
          {live
            ? t(
                "来源为 MT5 快照年度成交表。客户已实现净盈亏按平仓成交的利润、佣金、库存费及费用折算为美元。A-book 区间盈亏和 LP 日结盈亏缺少已核实数据时，残差显示为 —。",
              )
            : t(
                "残差 = A-book 区间盈亏（客户口径）− 全部 LP 日盈亏。Demo 每日汇总和归因明细来自两份原型快照，部分交易日的 A-book 区间盈亏与所列明细合计有差异。",
              )}
        </p>
      </form>
      <Failure error={mt5.error ?? summary.error ?? attributionRows.error} />
      {(
        [
          [
            days,
            live ? liveDayColumns : demoDayColumns,
            "每日对账 · A-book 区间盈亏 vs Σ LP 盈亏",
            "ab-reconciliation",
          ],
          [
            detail,
            live ? liveSymbolColumns : attribution,
            live ? "平仓核对明细 · 按品种" : "每日归因明细",
            "ab-daily-attribution",
          ],
        ] as const
      ).map(([rows, cols, title, name]) => (
        <ReportBlock
          key={name}
          title={title}
          actions={exportButton(name + "-" + q.join("_"), cols, rows)}
        >
          <p>
            {rows.length}{" "}
            {name === "ab-reconciliation"
              ? t("天 · 金额为客户口径（客户盈利为正）")
              : t("条记录")}
          </p>
          <DealerTable rows={rows} columns={cols} />
        </ReportBlock>
      ))}
    </>
  );
}
const snapColumns: Columns = [
  ["triggerAtBroker", "时间"],
  ["sourceLabel", "来源"],
  ["server", "服务器"],
  ["login", "账号"],
  ["name", "姓名"],
  ["groupAtCapture", "组"],
  ["operation", "操作"],
  ["equity", "净值"],
  ["balance", "余额"],
  ["credit", "信用"],
  ["floating", "浮动盈亏"],
  ["currency", "币种"],
];
function localSnapshotExport(r: Row): string[][] {
  const rowLabel = (key: string) => r[key] ?? "";
  const action = readable(r.triggerAction);
  const base = [
    r.triggerAtBroker,
    r.effectiveAt,
    readable(r.triggerType),
    action,
    r.server,
    r.login,
    r.name,
    r.email,
    r.oldGroup,
    r.newGroup,
    r.groupAtCapture,
    action,
    ...["fractionBefore", "fractionAfter"].map((k) =>
      r[k] == null ? "" : Number(r[k]) * 100,
    ),
    r.direction,
    r.transferLots,
    r.anchorFloatingUsd,
    r.actor,
    r.note,
    r.status,
    r.capturedAtBroker,
    r.acctSnapTimeUtc,
    r.currency,
    ...[
      "equity",
      "balance",
      "credit",
      "floating",
      "usdRate",
      "equityUsd",
      "balanceUsd",
      "creditUsd",
      "floatingUsd",
      "positionsCount",
    ].map(rowLabel),
  ];
  const open = r.positions as Row[];
  return (open.length ? open : [{}]).map((p) =>
    [...base, ...positions.map(([k]) => p[k])].map((v) => String(v ?? "")),
  );
}
function Snapshots({ today }: { today: string }) {
  const live = dataMode() === "live";
  const data = useResource<Capture>(live ? null : base + "ab-snapshots");
  const headers = live
    ? [
        ..."时间|生效时间|来源|操作|服务器|交易账号|姓名|邮箱|原组别|新组别|采集组别|操作说明|原 A %|新 A %|方向|结转手数|锚点浮动|操作人|备注|状态|采集时间|账户快照时间|币种|权益|余额|信用|浮动盈亏|美元汇率|权益 USD|余额 USD|信用 USD|浮动 USD|持仓数".split(
          "|",
        ),
        ...positions.map(([, l]) => l),
      ]
    : (data.data?.headers ?? []);
  const defaults = {
    from: shortDate(today, 29),
    to: today,
    server: "",
    login: "",
    name: "",
    email: "",
    type: "",
    groups: [] as string[],
    book: "",
    open: false,
  };
  const [edits, set] = useState<Partial<typeof defaults>>({});
  const q = { ...defaults, ...edits };
  const [detail, show] = useState<Row>();
  const local = useResource<Row[]>("/reports/hub-abadmin/local-snapshots");
  const raw = [
    ...(local.data ?? []).map((r): Row => ({
      ...r,
      exportRows: localSnapshotExport(r),
    })),
    ...(data.data?.rows ?? []),
  ];
  const records = raw
    .filter((r) => {
      const day = String(r.triggerAtBroker).slice(0, 10),
        group = String(r.groupAtCapture ?? "");
      return (
        (!q.from || q.from <= day) &&
        (!q.to || q.to >= day) &&
        (!q.server || r.server === q.server) &&
        (!q.type || r.triggerType === q.type) &&
        (!q.groups.length || q.groups.includes(group)) &&
        (!q.book ||
          q.book ===
            (live
              ? r.fractionAfter == null
                ? ""
                : Number(r.fractionAfter) === 0
                  ? "b"
                  : Number(r.fractionAfter) === 1
                    ? "a"
                    : "hybrid"
              : groupBook(group))) &&
        (!q.open || Number(r.positionsCount) > 0) &&
        (["login", "name", "email"] as const).every((k) =>
          String(r[k] ?? "")
            .toLowerCase()
            .includes(q[k].toLowerCase().trim()),
        )
      );
    })
    .map((r): Row => ({
      ...r,
      sourceLabel: readable(r.triggerType) + " · " + readable(r.triggerAction),
      operation: (r.exportRows as string[][])?.[0]?.[11] ?? "—",
    }));
  function exportSnaps(all: boolean) {
    const header = headers.slice(0, all ? undefined : 33);
    const values = records
      .flatMap((r) => {
        const lines = r.exportRows as string[][];
        return all ? lines : lines.slice(0, 1);
      })
      .map((line) => Object.fromEntries(header.map((h, i) => [h, line[i]])));
    downloadTable(
      "ab-snapshots-" + q.from + "_" + q.to + (all ? "-positions" : ""),
      header.map((h) => [h, h]),
      values,
    );
  }
  function pick(k: "server" | "type" | "book", title: string, opts: string[]) {
    return (
      <label>
        {t(title)}
        <select
          value={q[k]}
          onChange={(e) => set({ ...q, [k]: e.target.value })}
        >
          <option value="">{t("全部")}</option>
          {opts.map((v) => (
            <option key={v} value={v}>
              {k === "book"
                ? { a: "A Book", b: "B Book", hybrid: "Hybrid" }[
                    v as "a" | "b" | "hybrid"
                  ]
                : readable(v)}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <>
      <div className="panel balance-filters">
        <div className="balance-filter-line">
          <DateFields {...q} change={(from, to) => set({ ...q, from, to })} />
          {pick("server", "服务器", [
            ...new Set(
              raw.filter((r) => r.server).map((r) => String(r.server)),
            ),
          ])}
          {(["login", "name", "email"] as const).map((k, i) => (
            <label key={k}>
              {t(["账号", "姓名", "邮箱"][i])}
              <Input
                value={q[k]}
                onChange={(e) => set({ ...q, [k]: e.target.value })}
              />
            </label>
          ))}
          <label>
            {t("组别筛选")}
            <Select
              mode="multiple"
              allowClear
              popupMatchSelectWidth={false}
              value={q.groups}
              placeholder={t("全部组别")}
              onChange={(groups) => set({ ...q, groups })}
              options={[...new Set(raw.map((r) => String(r.groupAtCapture)))]
                .sort()
                .map((value) => ({ value, label: value }))}
            />
          </label>
          {pick("type", "来源", [
            ...new Set(raw.map((r) => String(r.triggerType))),
          ])}
          {pick("book", "A/B Book", ["a", "b", "hybrid"])}
          <Checkbox
            checked={q.open}
            onChange={(e) => set({ ...q, open: e.target.checked })}
          >
            {t("只看带仓")}
          </Checkbox>
        </div>
      </div>
      <Failure error={data.error ?? local.error} />
      <ReportBlock
        title="A/B归因截图"
        actions={
          <Space wrap>
            <small>
              {records.length} {t("条记录")}
            </small>
            <Button onClick={() => exportSnaps(false)}>
              ⬇ {t("导出 CSV")}
            </Button>
            <Button onClick={() => exportSnaps(true)}>
              ⬇ {t("导出 CSV（含持仓）")}
            </Button>
          </Space>
        }
      >
        <Table
          size="small"
          rowKey="id"
          loading={data.loading}
          scroll={{ x: "max-content" }}
          pagination={false}
          dataSource={records}
          expandable={{
            rowExpandable: (r) => !!Number(r.positionsCount),
            expandedRowRender: (r) => (
              <DealerTable columns={positions} rows={r.positions as Row[]} />
            ),
          }}
          columns={[
            ...snapColumns.map(([k, l]) => ({
              title: t(l),
              dataIndex: k,
              render: (v: unknown, r: Row) => {
                if (v == null) return "—";
                if (["equity", "balance", "credit", "floating"].includes(k))
                  return (
                    <div>
                      {Number(v).toLocaleString("en-US", {
                        minimumFractionDigits: 2,
                      })}
                      {r.currency !== "USD" && (
                        <small className="routing-secondary">
                          {reportNumber("pnlUsd", r[k + "Usd"])}
                        </small>
                      )}
                    </div>
                  );
                return String(v ?? "—");
              },
            })),
            {
              title: t("持仓"),
              render: (_, r) => (
                <Space>
                  {String(r.positionsCount)} {t("笔")}
                  <Button size="small" onClick={() => show(r)}>
                    {t("详情")}
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </ReportBlock>
      <Modal
        open={!!detail}
        title={t("A/B归因截图")}
        footer={null}
        width="min(1050px,95vw)"
        onCancel={() => show(undefined)}
      >
        {detail && (
          <>
            {headers.slice(0, 33).map((h, i) => (
              <div key={h} className="snap-detail">
                <span>{t(h)}</span>
                <b>{(detail.exportRows as string[][])[0][i] || "—"}</b>
              </div>
            ))}
            <DealerTable columns={positions} rows={detail.positions as Row[]} />
          </>
        )}
      </Modal>
    </>
  );
}
export default function DealerRouting({ editable }: { editable: boolean }) {
  const [tab, setTab] = useState("rules"),
    [version, reload] = useState(0);
  const live = dataMode() === "live";
  const threshold = useResource<Capture>(
    live ? null : base + "lp-alert-thresholds",
  );
  const opts = useResource<{ to: string }>(
    live ? "/mt5/country-analysis/options" : "/reports/hub-clients/periods",
  );
  return (
    <div className="balance-report dealer-risk">
      <div className="balance-heading">
        <h1>{t("A/B 归因管理")}</h1>
        <span>
          {t(
            "STP 路由规则、账号 STP 记录、带仓转事件、归因截图及 A-book 与 LP 盈亏对账。",
          )}
        </span>
      </div>
      <Tabs
        activeKey={tab}
        onChange={setTab}
        tabBarExtraContent={
          <Button
            onClick={() => {
              reload((v) => v + 1);
              threshold.reload();
            }}
          >
            {t("刷新")}
          </Button>
        }
        items={[
          ["rules", "比例规则"],
          ["logs", "STP Logs"],
          ["events", "带仓转事件"],
          ["snap", "A/B归因截图"],
          ["recon", "对账"],
        ].map(([key, label]) => ({ key, label: t(label) }))}
      />
      <div key={tab + version}>
        {tab === "rules" ? (
          <Routing editable={editable} dealer />
        ) : tab === "logs" || tab === "events" ? (
          <HistoryView carry={tab === "events"} editable={editable} />
        ) : tab === "snap" ? (
          <Snapshots today={opts.data?.to ?? ""} />
        ) : (
          <ReconView today={opts.data?.to ?? ""} />
        )}
      </div>
      <Failure error={threshold.error ?? opts.error} />
      <ReportBlock
        title="LP 告警阈值"
        actions={
          !live && <Button onClick={threshold.reload}>{t("刷新")}</Button>
        }
      >
        <p>
          {t(
            "Hub 的 LP 监控按这几个阈值触发；告警本身会作为 HUB 行出现在平台告警中心。",
          )}
        </p>
        {live && (
          <p className="routing-secondary">
            {t("Live 尚未配置 LP 监控阈值来源。")}
          </p>
        )}
        <DealerTable rows={threshold.data?.rows ?? []} columns={thresholds} />
      </ReportBlock>
    </div>
  );
}
function HistoryView({
  carry,
  editable,
}: {
  carry: boolean;
  editable: boolean;
}) {
  const path = "/routing-rules/attribution/" + (carry ? "events" : "logs"),
    data = useResource<Row[]>(path);
  const servers = useResource<{ servers: string[] }>(
    "/reports/hub-balance/options",
  );
  const [editing, setEditing] = useState<Row>(),
    [busy, setBusy] = useState(false);
  const { message } = App.useApp();
  const rows = historyRows(data.data ?? [], carry),
    columns = carry ? events : logs;
  const fields: Columns = [
    ["server", "服务器"],
    ["login", "账号"],
    ["groupPattern", "账户组掩码"],
    ["symbolPattern", "品种掩码"],
    ...((carry
      ? [
          ["eventTime", "时间 T"],
          ["direction", "方向"],
          ["transferredLots", "手数"],
          ["fractionAfter", "转后 A%"],
          ["anchorFloatingUsd", "锚点浮动（USD）"],
        ]
      : [
          ["securityPattern", "品种类别掩码"],
          ["fractionA", "A %"],
          ["effectiveFrom", "生效时间"],
          ["effectiveTo", "结束时间"],
        ]) as Columns),
    ["note", "备注"],
  ];
  async function change(row: Row, values?: Row) {
    setBusy(true);
    try {
      if (values) {
        const change: Row = {};
        for (const [key] of fields) {
          const v = values[key];
          change[key] =
            v === undefined || v === ""
              ? null
              : key.startsWith("fraction")
                ? Number(v) / 100
                : typeof v === "string" &&
                    ["effectiveFrom", "effectiveTo", "eventTime"].includes(key)
                  ? v.replace("T", " ")
                  : v;
        }
        await write(
          row.id == null
            ? path
            : path + "/" + row.id + "?revision=" + row.revision,
          row.id == null ? "POST" : "PUT",
          change,
        );
      } else
        await write(
          path + "/" + row.id + "?revision=" + row.revision,
          "DELETE",
        );
      setEditing(undefined);
      data.reload();
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <ReportBlock
      title={carry ? "带仓转事件" : "账号 STP 记录"}
      actions={
        <Space>
          <small className="routing-secondary">
            {data.data ? rows.length + " " + t("条记录") : "—"}
          </small>
          {editable && dataMode() === "live" && (
            <Button onClick={() => setEditing({})}>{t("新增")}</Button>
          )}
          {exportButton(carry ? "ab-events" : "stp-logs", columns, rows)}
        </Space>
      }
    >
      {!carry && (
        <p>
          {t(
            "账号 STP 记录 —— 供 A/B Book PnL 归因（带生效窗口）；路由请去『比例规则』。",
          )}
        </p>
      )}
      {carry && dataMode() === "live" && (
        <p>
          {t(
            "此处登记手工确认的归因记录。有交易账号的变更会保存当时的账户及持仓快照。",
          )}
        </p>
      )}
      <Failure error={data.error} retry={data.reload} />
      <Table<Row>
        rowKey="id"
        size="small"
        dataSource={rows}
        pagination={false}
        loading={data.loading}
        scroll={{ x: "max-content" }}
        columns={[
          ...columns.map(([key, l]) => ({
            title: t(l),
            dataIndex: key,
            render: (v: unknown) => reportNumber(key, v) ?? String(v ?? "—"),
          })),
          ...(editable
            ? [
                {
                  title: t("操作"),
                  render: (_: unknown, r: Row) => (
                    <Space>
                      <Button size="small" onClick={() => setEditing(r)}>
                        {t("编辑")}
                      </Button>
                      <Popconfirm
                        title={t("确认删除这条记录？")}
                        onConfirm={() => change(r)}
                      >
                        <Button size="small" danger>
                          {t("删除")}
                        </Button>
                      </Popconfirm>
                    </Space>
                  ),
                },
              ]
            : []),
        ]}
      />
      {editing && (
        <Modal
          open
          title={t(
            editing.id == null
              ? "新增"
              : carry
                ? "编辑带仓转事件"
                : "编辑 STP 记录",
          )}
          onCancel={() => setEditing(undefined)}
          footer={null}
        >
          <Form
            layout="vertical"
            initialValues={{
              ...editing,
              ...Object.fromEntries(
                fields
                  .filter(([k]) => k.startsWith("fraction"))
                  .map(([k]) => [
                    k,
                    editing[k] == null ? undefined : Number(editing[k]) * 100,
                  ]),
              ),
              ...Object.fromEntries(
                fields
                  .filter(([k]) =>
                    ["eventTime", "effectiveFrom", "effectiveTo"].includes(k),
                  )
                  .map(([k]) => [
                    k,
                    editing[k]
                      ? String(editing[k]).replace(" ", "T")
                      : undefined,
                  ]),
              ),
            }}
            onFinish={(v) => change(editing, v)}
          >
            {fields.map(([k, l]) => (
              <Form.Item
                key={k}
                name={k}
                label={t(l)}
                rules={[
                  {
                    required: [
                      "fractionAfter",
                      "fractionA",
                      "effectiveFrom",
                      "eventTime",
                      "direction",
                      "transferredLots",
                    ].includes(k),
                  },
                ]}
              >
                {k === "server" ? (
                  <Select
                    allowClear
                    options={servers.data?.servers.map((v) => ({
                      value: v,
                      label: v,
                    }))}
                  />
                ) : k === "direction" ? (
                  <Select
                    options={["A2B", "B2A"].map((value) => ({
                      value,
                      label: readable(value),
                    }))}
                  />
                ) : k.startsWith("fraction") ? (
                  <InputNumber min={0} max={100} />
                ) : ["login", "transferredLots", "anchorFloatingUsd"].includes(
                    k,
                  ) ? (
                  <InputNumber
                    min={
                      k === "login"
                        ? 1
                        : k === "transferredLots"
                          ? 0.000001
                          : undefined
                    }
                    precision={k === "login" ? 0 : undefined}
                  />
                ) : ["eventTime", "effectiveFrom", "effectiveTo"].includes(
                    k,
                  ) ? (
                  <Input type="datetime-local" step={1} />
                ) : (
                  <Input maxLength={1000} />
                )}
              </Form.Item>
            ))}
            <Button type="primary" htmlType="submit" loading={busy}>
              {t("保存")}
            </Button>
          </Form>
        </Modal>
      )}
    </ReportBlock>
  );
}
