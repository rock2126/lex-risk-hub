import { t } from "../i18n/locale";
import { Button, Space, Form, Input, Table, Tag } from "antd";
import { useState } from "react";
import { useResource } from "../api/client";
import { Failure } from "../components/Results";

interface AuditRecord {
  id: number;
  createdAt: string;
  actor: string;
  menu: string;
  feature: string;
  action: string;
  entityId: string;
  detail: string;
}

export default function Audit() {
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [form] = Form.useForm();
  const list = useResource<AuditRecord[]>(
    "/audit?" + new URLSearchParams({ ...filters, page: String(page) }),
  );
  return (
    <>
      <div className="heading">
        <h1>{t("操作审计")}</h1>
        <Button onClick={list.reload}>{t("刷新")}</Button>
      </div>
      <div className="panel">
        <Form
          form={form}
          layout="inline"
          className="filters"
          onFinish={(values) => {
            setPage(1);
            setFilters(
              Object.fromEntries(
                Object.entries(values)
                  .filter(([, v]) => v)
                  .map(([k, v]) => [k, String(v).trim()]),
              ),
            );
          }}
        >
          {Object.entries({
            actor: t("操作人"),
            menu: t("所属菜单"),
            action: t("操作 / 细节包含"),
            entityId: t("对象 ID"),
            from: t("UTC 起始日"),
            to: t("UTC 截止日"),
          }).map(([key, text]) => (
            <Form.Item name={key} key={key} label={text}>
              <Input
                allowClear
                type={key === "from" || key === "to" ? "date" : "text"}
              />
            </Form.Item>
          ))}
          <Button type="primary" htmlType="submit">
            {t("查询")}
          </Button>
          <Button
            onClick={() => {
              form.resetFields();
              setFilters({});
              setPage(1);
            }}
          >
            {t("重置")}
          </Button>
        </Form>
        <Failure error={list.error} />
        <Table<AuditRecord>
          size="small"
          rowKey="id"
          loading={list.loading}
          pagination={false}
          scroll={{ x: 980 }}
          dataSource={list.data || []}
          columns={[
            {
              title: t("操作时间（UTC）"),
              dataIndex: "createdAt",
              width: 240,
              render: (value: string) => (
                <span style={{ whiteSpace: "nowrap" }}>{value}</span>
              ),
            },
            {
              title: t("操作人"),
              dataIndex: "actor",
              width: 110,
            },
            {
              title: t("所属菜单"),
              dataIndex: "menu",
              width: 130,
              render: (value: string) => <Tag color="blue">{value || "—"}</Tag>,
            },
            {
              title: t("操作功能"),
              dataIndex: "feature",
              width: 190,
            },
            {
              title: t("对象 ID"),
              dataIndex: "entityId",
              width: 110,
              render: (value: string) => value || "—",
            },
            {
              title: t("操作细节"),
              dataIndex: "detail",
              render: (value: string, row: AuditRecord) => (
                <span style={{ wordBreak: "break-word" }}>
                  {value || row.action}
                </span>
              ),
            },
          ]}
        />
        <Space className="pager">
          <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>
            {t("上一页")}
          </Button>
          <span>{page}</span>
          <Button
            disabled={list.data?.length !== 100}
            onClick={() => setPage(page + 1)}
          >
            {t("下一页")}
          </Button>
        </Space>
      </div>
    </>
  );
}
