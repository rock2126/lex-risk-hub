import { useState } from "react";
import {
  App,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Switch,
  Table,
  Tag,
} from "antd";
import { useResource, write, messageOf } from "../../api/client";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";

export interface Company {
  id?: number;
  code: string;
  name: string;
  active: boolean;
  products: string[];
  platforms: string[];
  maxMt5Sources: number;
  revision: number;
}
const blank: Company = {
  code: "",
  name: "",
  active: true,
  products: ["HUB", "RG"],
  platforms: ["MT5"],
  maxMt5Sources: 1,
  revision: 0,
};
export const companyPath = "/admin/companies";
export default function Companies({ list }: {
  list: ReturnType<typeof useResource<Company[]>>;
}) {
  const sources = useResource<{ platform: string }[]>("/sources/options");
  const [editing, setEditing] = useState<Company>();
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const { message } = App.useApp();
  async function save(values: Company) {
    if (!editing) return;
    setBusy(true);
    try {
      await write(
        editing.id ? companyPath + "/" + editing.id : companyPath,
        editing.id ? "PUT" : "POST",
        { ...editing, ...values },
      );
      setEditing(undefined);
      list.reload();
      message.success(t("已保存"));
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <section className="panel">
        <h2>{t("公司管理")}</h2>
        <div className="table-toolbar">
          <Input.Search
            aria-label={t("搜索公司")}
            placeholder={t("公司代码或名称")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            allowClear
            style={{ maxWidth: 320 }}
          />
          <Button type="primary" onClick={() => setEditing(blank)}>
            {t("新增公司")}
          </Button>
        </div>
        <Failure error={list.error} retry={list.reload} />
        <Table
          size="small"
          rowKey="id"
          loading={list.loading}
          scroll={{ x: 850 }}
          dataSource={list.data?.filter((c) =>
            (c.code + " " + c.name)
              .toLowerCase()
              .includes(search.toLowerCase()),
          )}
          columns={[
            { title: t("公司代码"), dataIndex: "code" },
            { title: t("公司名称"), dataIndex: "name" },
            { title: t("产品"), render: (_, c) => c.products.join(" · ") },
            { title: t("平台"), render: (_, c) => c.platforms.join(" · ") },
            {
              title: t("数据源配额"),
              render: (_, c) => `MT5 ${c.maxMt5Sources}`,
            },
            {
              title: t("状态"),
              render: (_, c) => (
                <Tag color={c.active ? "green" : "default"}>
                  {t(c.active ? "启用" : "停用")}
                </Tag>
              ),
            },
            {
              title: t("操作"),
              render: (_, c) => (
                <Button size="small" onClick={() => setEditing(c)}>
                  {t("编辑")}
                </Button>
              ),
            },
          ]}
        />
      </section>
      {editing && (
        <Modal
          open
          onCancel={() => { if (!busy) setEditing(undefined); }}
          title={t(editing.id ? "编辑公司" : "新增公司")}
          footer={null}
        >
          <Form layout="vertical" disabled={busy} initialValues={editing} onFinish={save}>
            <div className="form-grid">
              <Form.Item
                name="code"
                label={t("公司代码")}
                rules={[{ required: true, pattern: /^[A-Za-z0-9_-]{1,50}$/ }]}
              >
                <Input maxLength={50} />
              </Form.Item>
              <Form.Item
                name="name"
                label={t("公司名称")}
                rules={[{ required: true, whitespace: true }]}
              >
                <Input maxLength={150} />
              </Form.Item>
            </div>
            <Form.Item
              name="products"
              label={t("产品")}
              rules={[{ required: true }]}
            >
              <Checkbox.Group
                options={[
                  { label: t("交易中心"), value: "HUB" },
                  { label: t("风控中心"), value: "RG" },
                ]}
              />
            </Form.Item>
            <Form.Item name="platforms" label={t("平台")} rules={[{ required: true }]}>
              <Checkbox.Group
                options={[
                  ...new Set([
                    "MT5",
                    ...(sources.data ?? []).map((s) => s.platform),
                    ...(editing?.platforms ?? []),
                  ]),
                ]}
              />
            </Form.Item>
            <Form.Item
              name="maxMt5Sources"
              label={"MT5 " + t("数据源配额")}
              extra={t("按公司独占的 MT5 数据源计数，0 表示不可新增。")}
              rules={[{ required: true }]}
            >
              <InputNumber min={0} max={Number.MAX_SAFE_INTEGER} precision={0} />
            </Form.Item>
            <Form.Item name="active" label={t("启用")} valuePropName="checked">
              <Switch />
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
