import { useState } from "react";
import { App, Button, Form, InputNumber, Modal, Table, Tag } from "antd";
import { messageOf, useResource, write } from "../../api/client";
import { Failure, ResultTable } from "../../components/Results";
import type { Row } from "../../api/types";
import { t } from "../../i18n/locale";
import { dataMode } from "../../api/mode";
interface Limit {
  core: string;
  netUsd: number | null;
  netLots: number;
  absUsd: number | null;
  limitUsd: number | null;
  limitSource: string;
  utilisationPct: number | null;
  status: string;
  revision: number;
  variants: Row[];
}
export default function ExposureLimits({ editable }: { editable: boolean }) {
  const live = dataMode() === "live";
  const data = useResource<Limit[]>("/exposure-limits");
  const [editing, setEditing] = useState<Limit>();
  const [busy, setBusy] = useState(false);
  const { message } = App.useApp();
  async function save({ amount }: { amount?: number }) {
    if (!editing) return;
    setBusy(true);
    try {
      await write(
        "/exposure-limits/" + encodeURIComponent(editing.core),
        "PUT",
        { revision: editing.revision, limitUsd: amount ?? null },
      );
      setEditing(undefined);
      data.reload();
      message.success(t("已保存"));
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="table-toolbar">
        <span>{t("按全部持仓的核心品种净敞口计算。达到 90% 预警，达到 100% 超限。仅在本页显示。")}</span>
        <Button onClick={data.reload}>{t("刷新")}</Button>
      </div>
      <Failure error={data.error} retry={data.reload} />
      <Table<Limit>
        rowKey="core"
        size="small"
        scroll={{ x: 800 }}
        loading={data.loading}
        dataSource={data.data}
        expandable={{
          rowExpandable: (row) => Boolean(row.variants?.length),
          expandedRowRender: (r) => (
            <ResultTable
              fields={["symbol", "netUsd", "netLots", "logins", "servers"]}
              rows={r.variants}
              loading={false}
            />
          ),
        }}
        columns={[
          { title: t("核心品种"), dataIndex: "core" },
          {
            title: t("净敞口（USD）"),
            dataIndex: "netUsd",
            render: (n) => n == null ? "—" : n.toLocaleString(),
          },
          { title: t("净手数"), dataIndex: "netLots" },
          {
            title: t("限额（USD）"),
            dataIndex: "limitUsd",
            render: (n) => n == null ? t("未设置") : n.toLocaleString(),
          },
          {
            title: t("使用率"),
            dataIndex: "utilisationPct",
            sorter: (a, b) => (a.utilisationPct ?? -1) - (b.utilisationPct ?? -1),
            render: (n) => n == null ? "—" : n + "%",
          },
          {
            title: t("状态"),
            dataIndex: "status",
            render: (s) => s === "unavailable" ? (
              <Tag color="orange">{t("缺少美元估值")}</Tag>
            ) : s === "unset" ? <Tag>{t("未设置")}</Tag> : (
              <Tag
                color={s === "breach" ? "red" : s === "warn" ? "gold" : "green"}
              >
                {t(s === "breach" ? "已超限" : s === "warn" ? "预警" : "正常")}
              </Tag>
            ),
          },
          ...(editable
            ? [
                {
                  title: t("操作"),
                  render: (_: unknown, r: Limit) => (
                    <Button size="small" onClick={() => setEditing(r)}>
                      {t("编辑限额")}
                    </Button>
                  ),
                },
              ]
            : []),
        ]}
      />
      {editing && (
        <Modal
          open
          title={editing.core + " · " + t("编辑限额")}
          onCancel={() => setEditing(undefined)}
          footer={null}
        >
          <Form
            layout="vertical"
            onFinish={save}
            initialValues={{
              amount: editing.limitSource === "sym" ? editing.limitUsd : null,
            }}
          >
            <Form.Item
              name="amount"
              label={t("限额（USD）")}
              extra={live ? t("留空清除该品种的限额") : t("留空恢复默认限额")}
              rules={[{ type: "number", min: 0.000001, max: Number.MAX_SAFE_INTEGER }]}
            >
              <InputNumber
                min={0.000001}
                precision={6}
                style={{ width: "100%" }}
              />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={busy}>
              {t("保存")}
            </Button>
          </Form>
        </Modal>
      )}
    </>
  );
}
