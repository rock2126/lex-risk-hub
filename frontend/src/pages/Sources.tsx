import {
  App,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popover,
  Switch,
  Table,
} from "antd";
import { useEffect, useState } from "react";
import { dataMode } from "../api/mode";
import { get, messageOf, useResource, write } from "../api/client";
import type { Source } from "../api/types";
import { Failure } from "../components/Results";
import { t } from "../i18n/locale";
import SourceStatus from "../components/SourceStatus";

type SourceRecord = Source & {
  configured: boolean;
  quoteFeed?: {
    state: string;
    subscribed: number;
    symbols: { symbol: string; state: string; lastTickMs?: number }[];
  };
  historyPartitions?: {
    partitionName: string;
    lastDeal: string;
    throughDeal: string;
    complete: boolean;
  }[];
};

type QuoteConfig = {
  host: string;
  port: number;
  login: string;
  server: string;
  symbols: string;
  hasPassword: boolean;
};

type ManagerConfig = {
  endpoint: string;
  serverName: string;
  serverAddress: string;
  serverZone: string;
  hasToken: boolean;
};

type SnapshotConfig = {
  jdbcUrl: string;
  username: string;
  sslMode: string;
  serverZone: string;
  hasPassword: boolean;
};

type EditValues = {
  name: string;
  active: boolean;
  host?: string;
  port?: number;
  login?: string;
  password?: string;
  server?: string;
  symbols?: string;
  endpoint?: string;
  token?: string;
  serverZone?: string;
  jdbcUrl?: string;
  username?: string;
  sslMode?: string;
};

type EditingSource =
  | { source: SourceRecord; kind: "mt5-quotes"; config: QuoteConfig }
  | { source: SourceRecord; kind: "mt5-manager"; config: ManagerConfig }
  | { source: SourceRecord; kind: "mt5-snapshot"; config: SnapshotConfig };

export default function Sources({ editable = false }: { editable?: boolean }) {
  const sources = useResource<SourceRecord[]>("/sources");
  const demo = dataMode() === "demo";
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<EditingSource | null>(null);
  const [loadingSource, setLoadingSource] = useState<number>();
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm<EditValues>();
  const { message } = App.useApp();
  const hasManagerSources = Boolean(
    sources.data?.some((source) => source.intake === "mt5-manager"),
  );
  useEffect(() => {
    if (demo || !hasManagerSources) return;
    const timer = window.setInterval(sources.reload, 5000);
    return () => window.clearInterval(timer);
  }, [demo, hasManagerSources, sources.reload]);

  async function beginEdit(source: SourceRecord) {
    setLoadingSource(source.id);
    try {
      form.resetFields();
      if (source.intake === "mt5-quotes") {
        const config = await get<QuoteConfig>(
          `/admin/sources/mt5-quotes/${source.id}`,
        );
        form.setFieldsValue({
          name: source.name,
          active: source.active ?? true,
          ...config,
        });
        setEditing({ source, kind: "mt5-quotes", config });
      } else if (source.intake === "mt5-manager") {
        const config = await get<ManagerConfig>(
          `/admin/sources/manager-api/${source.id}`,
        );
        form.setFieldsValue({
          name: source.name,
          active: source.active ?? true,
          ...config,
        });
        setEditing({ source, kind: "mt5-manager", config });
      } else if (source.id === 103 && source.intake === "managed") {
        const config = await get<SnapshotConfig>(
          `/admin/sources/mt5-snapshot/${source.id}`,
        );
        form.setFieldsValue({
          name: source.name,
          active: source.active ?? true,
          jdbcUrl: config.jdbcUrl,
          username: config.username,
          sslMode: config.sslMode,
          serverZone: config.serverZone,
        });
        setEditing({ source, kind: "mt5-snapshot", config });
      }
    } catch (error) {
      message.error(messageOf(error));
    } finally {
      setLoadingSource(undefined);
    }
  }

  async function save() {
    if (!editing) return;
    try {
      const values = await form.validateFields();
      setSaving(true);
      const path =
        editing.kind === "mt5-quotes"
          ? `/admin/sources/mt5-quotes/${editing.source.id}`
          : editing.kind === "mt5-manager"
            ? `/admin/sources/manager-api/${editing.source.id}`
            : `/admin/sources/mt5-snapshot/${editing.source.id}`;
      await write(path, "PUT", {
        ...values,
        revision: editing.source.revision ?? 0,
      });
      message.success(t("数据源配置已保存"));
      setEditing(null);
      sources.reload();
    } catch (error) {
      if (error instanceof Error && "errorFields" in error) return;
      message.error(messageOf(error));
    } finally {
      setSaving(false);
    }
  }

  const canEdit = editable && !demo;
  return (
    <>
      <div className="heading">
        <h1>{t("实时数据源")}</h1>
        <div>
          <Button onClick={sources.reload}>{t("刷新")}</Button>
        </div>
      </div>
      <Failure error={sources.error} retry={sources.reload} />
      <div className="panel">
        <div className="table-toolbar">
          <Input.Search
            style={{ maxWidth: 300 }}
            allowClear
            placeholder={t("搜索数据源")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Table<SourceRecord>
          size="small"
          rowKey="id"
          loading={sources.loading}
          pagination={false}
          scroll={{ x: "max-content" }}
          dataSource={sources.data?.filter((s) =>
            (s.name + " " + (s.serverName ?? "") + " " + s.platform + " " + s.id)
              .toLowerCase()
              .includes(search.trim().toLowerCase()),
          )}
          columns={[
            { title: "ID", dataIndex: "id" },
            {
              title: t("数据源"),
              dataIndex: "name",
              render: (name: string) => name,
            },
            { title: t("平台"), dataIndex: "platform" },
            {
              title: t("服务器名称"),
              dataIndex: "serverName",
              render: (value) => <span translate="no">{value || "—"}</span>,
            },
            {
              title: <span style={{ whiteSpace: "nowrap" }}>{t("规则")}</span>,
              dataIndex: "ruleCount",
              width: 72,
            },
            { title: t("告警"), dataIndex: "alertCount" },
            ...(sources.data?.some((s) => s.quoteFeed)
              ? [
                  {
                    title: t("行情订阅"),
                    key: "quotes",
                    render: (_: unknown, s: SourceRecord) => {
                      const feed = s.quoteFeed;
                      if (!feed) return "—";
                      return (
                        <Popover
                          trigger="click"
                          placement="bottomLeft"
                          content={
                            <div
                              className="source-quote-list"
                              role="table"
                              aria-label={t("行情订阅明细")}
                            >
                              <div
                                className="source-quote-row source-quote-heading"
                                role="row"
                              >
                                <span role="columnheader">{t("品种")}</span>
                                <span role="columnheader">
                                  {t("最近报价（UTC）")}
                                </span>
                              </div>
                              {feed.symbols.map((row) => (
                                <div
                                  className="source-quote-row"
                                  role="row"
                                  key={row.symbol}
                                >
                                  <strong
                                    className="source-quote-symbol"
                                    role="cell"
                                  >
                                    {row.symbol}
                                  </strong>
                                  <span
                                    className="source-quote-value"
                                    role="cell"
                                  >
                                    {row.state === "UNAVAILABLE"
                                      ? t("终端不支持")
                                      : row.lastTickMs
                                        ? new Date(
                                            row.lastTickMs,
                                          ).toISOString()
                                        : t("等待首笔报价")}
                                  </span>
                                </div>
                              ))}
                            </div>
                          }
                        >
                          <Button
                            type="link"
                            size="small"
                            className="source-quote-summary"
                          >
                            {feed.state} · {feed.subscribed} /{" "}
                            {feed.symbols.length}
                          </Button>
                        </Popover>
                      );
                    },
                  },
                ]
              : []),
            ...(sources.data?.some((s) => s.historyPartitions?.length)
              ? [
                  {
                    title: t("历史成交同步"),
                    key: "history",
                    render: (_: unknown, s: SourceRecord) =>
                      s.historyPartitions?.length
                        ? s.historyPartitions.map((p) => (
                            <div key={p.partitionName}>
                              {p.partitionName} ·{" "}
                              {p.complete
                                ? t("已完成")
                                : p.lastDeal + " / " + p.throughDeal}
                            </div>
                          ))
                        : "—",
                  },
                ]
              : []),
            { title: t("状态"), render: (_, s) => <SourceStatus source={s} /> },
            {
              title: (
                <span style={{ whiteSpace: "nowrap" }}>
                  {t("上次成功采集（UTC）")}
                </span>
              ),
              dataIndex: "lastSuccessAt",
              render: (v) => <span style={{ whiteSpace: "nowrap" }}>{v ?? "—"}</span>,
            },
            {
              title: (
                <span style={{ whiteSpace: "nowrap" }}>
                  {t("最近源数据（UTC）")}
                </span>
              ),
              dataIndex: "sourceAsOf",
              render: (v) => <span style={{ whiteSpace: "nowrap" }}>{v ?? "—"}</span>,
            },
            {
              title: t("最近错误"),
              dataIndex: "lastError",
              render: (v) => v ?? "—",
            },
            ...(canEdit
              ? [
                  {
                    title: t("操作"),
                    key: "actions",
                    fixed: "right" as const,
                    width: 72,
                    render: (_: unknown, source: SourceRecord) =>
                      source.intake === "mt5-quotes" ||
                      source.intake === "mt5-manager" ||
                      (source.id === 103 && source.intake === "managed") ? (
                        <Button
                          type="link"
                          loading={loadingSource === source.id}
                          disabled={
                            loadingSource !== undefined &&
                            loadingSource !== source.id
                          }
                          onClick={() => void beginEdit(source)}
                        >
                          {t("编辑")}
                        </Button>
                      ) : (
                        "—"
                      ),
                  },
                ]
              : []),
          ]}
        />
      </div>
      <Modal
        open={editing !== null}
        title={t("编辑数据源")}
        width={640}
        centered
        confirmLoading={saving}
        onCancel={() => setEditing(null)}
        onOk={() => void save()}
        destroyOnClose
      >
        {editing && (
          <Form form={form} layout="vertical" size="middle">
            <div className="form-grid" style={{ gridTemplateColumns: "1fr auto", alignItems: "start" }}>
              <Form.Item
                name="name"
                label={t("数据源名称")}
                rules={[{ required: true, max: 120 }]}
              >
                <Input maxLength={120} />
              </Form.Item>
              <Form.Item
                name="active"
                label={t("启用")}
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
            </div>
            {editing.kind === "mt5-quotes" ? (
              <>
                <div className="form-grid" style={{ gridTemplateColumns: "2fr 1fr" }}>
                  <Form.Item
                    name="host"
                    label={t("主机")}
                    rules={[{ required: true, max: 255 }]}
                  >
                    <Input maxLength={255} />
                  </Form.Item>
                  <Form.Item
                    name="port"
                    label={t("端口")}
                    rules={[{ required: true, type: "number", min: 1, max: 65535 }]}
                  >
                    <InputNumber min={1} max={65535} precision={0} style={{ width: "100%" }} />
                  </Form.Item>
                </div>
                <div className="form-grid">
                  <Form.Item
                    name="login"
                    label={t("登录")}
                    rules={[{ required: true, pattern: /^[1-9]\d{0,18}$/ }]}
                  >
                    <Input inputMode="numeric" />
                  </Form.Item>
                  <Form.Item
                    name="password"
                    label={t("MT5 密码")}
                    rules={[
                      {
                        required: !editing.config.hasPassword,
                        message: t("请输入密码"),
                      },
                    ]}
                    extra={t("留空保留现有密码")}
                  >
                    <Input.Password autoComplete="new-password" />
                  </Form.Item>
                </div>
                <Form.Item
                  name="server"
                  label={t("服务器名称")}
                  rules={[{ required: true, max: 120 }]}
                >
                  <Input maxLength={120} />
                </Form.Item>
                <Form.Item
                  name="symbols"
                  label={t("交易品种，逗号分隔")}
                  rules={[{ required: true, max: 5000 }]}
                >
                  <Input.TextArea rows={2} />
                </Form.Item>
              </>
            ) : editing.kind === "mt5-manager" ? (
              <>
                <Form.Item
                  name="endpoint"
                  label={t("Manager API 地址")}
                  rules={[{ required: true, max: 2048, type: "url" }]}
                >
                  <Input maxLength={2048} />
                </Form.Item>
                <div className="form-grid">
                  <Form.Item
                    name="token"
                    label={t("内部访问令牌（可选）")}
                    extra={t("留空保留现有令牌")}
                  >
                    <Input.Password autoComplete="new-password" />
                  </Form.Item>
                  <Form.Item
                    name="serverZone"
                    label={t("服务器时区")}
                    rules={[{ required: true, max: 80 }]}
                  >
                    <Input maxLength={80} />
                  </Form.Item>
                </div>
                <Form.Item label={t("Manager API 服务器")}>
                  <Input
                    value={`${editing.config.serverName} · ${editing.config.serverAddress}`}
                    readOnly
                  />
                </Form.Item>
              </>
            ) : (
              <>
                <Form.Item
                  name="jdbcUrl"
                  label={t("MySQL JDBC 地址")}
                  rules={[
                    { required: true, max: 2048 },
                    {
                      pattern: /^jdbc:mysql:\/\/[^/?#]+\/[^?\s]+(?:\?[^\s]*)?$/,
                      message: t("请输入有效的 MySQL JDBC 地址"),
                    },
                  ]}
                >
                  <Input maxLength={2048} />
                </Form.Item>
                <div className="form-grid">
                  <Form.Item
                    name="username"
                    label={t("MySQL 用户名")}
                    rules={[{ required: true, max: 255 }]}
                  >
                    <Input maxLength={255} autoComplete="username" />
                  </Form.Item>
                  <Form.Item
                    name="password"
                    label={t("MySQL 密码")}
                    rules={[
                      {
                        required: !editing.config.hasPassword,
                        message: t("请输入密码"),
                      },
                      { max: 2000 },
                    ]}
                    extra={t("留空保留现有密码")}
                  >
                    <Input.Password autoComplete="new-password" />
                  </Form.Item>
                </div>
                <div className="form-grid">
                  <Form.Item name="sslMode" label={t("MySQL TLS 模式")}>
                    <Input placeholder="DISABLED / PREFERRED / REQUIRED" />
                  </Form.Item>
                  <Form.Item
                    name="serverZone"
                    label={t("服务器时区")}
                    rules={[{ required: true, max: 80 }]}
                  >
                    <Input maxLength={80} />
                  </Form.Item>
                </div>
              </>
            )}
          </Form>
        )}
      </Modal>
    </>
  );
}
