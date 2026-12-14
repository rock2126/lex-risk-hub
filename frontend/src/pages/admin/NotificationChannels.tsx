import { useState } from "react";
import {
  App,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
} from "antd";
import { messageOf, useResource, write } from "../../api/client";
import type { Row } from "../../api/types";
import { Failure, ResultTable } from "../../components/Results";
import { t } from "../../i18n/locale";

interface Config {
  channel: string;
  enabled: boolean;
  smtpId?: number;
  sender?: string;
  senderName?: string;
  recipient?: string;
  hasDestination: boolean;
  hasCredential: boolean;
  revision: number;
}
interface Changes extends Config {
  credential?: string;
  destination?: string;
  clearCredential?: boolean;
  clearDestination?: boolean;
}
interface MailService {
  id: number;
  name: string;
  host: string;
  port: number;
  useTls: boolean;
  user: string;
  hasPassword: boolean;
  verifiedSenders: string[];
  assignedCompanyIds: number[];
  revision: number;
}
interface MailServiceChanges {
  name: string;
  host: string;
  port: number;
  useTls: boolean;
  user: string;
  password?: string;
  clearPassword?: boolean;
  verifiedSenders: string[];
  assignedCompanyIds: number[];
  revision: number;
}
const labels: Record<string, string> = {
  email: "Email",
  http: "HTTP",
  telegram: "Telegram",
  lark: "Lark",
  slack: "Slack",
  teams: "Microsoft Teams",
};
export default function NotificationChannels({
  editable = true,
  mailEditable = editable,
}: {
  editable?: boolean;
  mailEditable?: boolean;
}) {
  const root = "/admin/channels";
  const mail = useResource<MailService[]>("/admin/mail-services");
  const companies = useResource<{ id: number; name: string; active: boolean }[]>(
    "/admin/companies",
  );
  const channels = useResource<Config[]>(root);
  const deliveries = useResource<Row[]>(root + "/deliveries");
  const [edit, setEdit] = useState<Config>(),
    [mailEdit, setMailEdit] = useState<MailService | "new">(),
    [busy, setBusy] = useState(false),
    [mailBusy, setMailBusy] = useState(false),
    [mailTesting, setMailTesting] = useState<number>();
  const [form] = Form.useForm<Changes>();
  const [mailForm] = Form.useForm<MailServiceChanges>();
  const smtpId = Form.useWatch("smtpId", form);
  const { message } = App.useApp();
  async function save(v: Changes) {
    if (!edit) return;
    setBusy(true);
    try {
      await write(root + "/" + edit.channel, "PUT", {
        ...v,
        revision: edit.revision,
      });
      setEdit(undefined);
      channels.reload();
      deliveries.reload();
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  async function saveMail(v: MailServiceChanges) {
    setMailBusy(true);
    try {
      const current = mailEdit === "new" ? undefined : mailEdit;
      await write(
        current ? `/admin/mail-services/${current.id}` : "/admin/mail-services",
        current ? "PUT" : "POST",
        { ...v, revision: current?.revision ?? 0 },
      );
      setMailEdit(undefined);
      mailForm.resetFields();
      mail.reload();
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setMailBusy(false);
    }
  }
  async function testMail(service: MailService) {
    setMailTesting(service.id);
    try {
      await write(`/admin/mail-services/${service.id}/test`, "POST");
      message.success(t("SMTP 连接成功"));
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setMailTesting(undefined);
    }
  }
  function startNewMail() {
    setMailEdit("new");
  }
  function editMail(service: MailService) {
    setMailEdit(service);
  }
  const email = edit?.channel === "email",
    bot = edit?.channel === "telegram",
    http = edit?.channel === "http";
  const mailInitial =
    mailEdit === "new"
      ? {
          name: "Cloudflare Email Sending",
          host: "smtp.mx.cloudflare.net",
          port: 465,
          useTls: true,
          user: "api_token",
          verifiedSenders: [],
          assignedCompanyIds: [],
        }
      : mailEdit;
  return (
    <section className="panel">
      <h2>{t("邮件服务")}</h2>
      <Failure error={channels.error ?? mail.error ?? companies.error} />
      {mailEditable && (
        <div className="table-toolbar">
          <Button type="primary" onClick={startNewMail}>
            {t("新增邮件服务")}
          </Button>
        </div>
      )}
      <Table<MailService>
        rowKey="id"
        size="small"
        loading={mail.loading}
        dataSource={mail.data ?? []}
        pagination={false}
        columns={[
          { title: t("名称"), dataIndex: "name" },
          { title: t("主机"), dataIndex: "host" },
          { title: t("端口"), dataIndex: "port" },
          { title: t("用户名"), dataIndex: "user" },
          {
            title: t("允许的发件人"),
            render: (_, service) => service.verifiedSenders.join(", "),
          },
          {
            title: t("操作"),
            render: (_, service) =>
              mailEditable && (
                <Space>
                  <Button size="small" onClick={() => editMail(service)}>
                    {t("编辑")}
                  </Button>
                  <Button
                    size="small"
                    loading={mailTesting === service.id}
                    onClick={() => testMail(service)}
                  >
                    {t("测试连接")}
                  </Button>
                </Space>
              ),
          },
        ]}
      />
      {mailEdit && (
        <Modal
          key={mailEdit === "new" ? "new" : mailEdit.id}
          title={mailEdit === "new" ? t("新增邮件服务") : t("编辑邮件服务")}
          open
          footer={null}
          onCancel={() => setMailEdit(undefined)}
        >
          <Form<MailServiceChanges>
            form={mailForm}
            initialValues={mailInitial}
            layout="vertical"
            onFinish={saveMail}
            preserve={false}
          >
            <Form.Item name="name" label={t("名称")} rules={[{ required: true }]}>
              <Input maxLength={150} />
            </Form.Item>
            <div className="form-grid">
              <Form.Item name="host" label={t("主机")} rules={[{ required: true }]}>
                <Input placeholder="smtp.mx.cloudflare.net" />
              </Form.Item>
              <Form.Item name="port" label={t("端口")} rules={[{ required: true }]}>
                <InputNumber min={1} max={65535} style={{ width: "100%" }} />
              </Form.Item>
            </div>
            <Form.Item name="useTls" label={t("TLS")} valuePropName="checked">
              <Switch />
            </Form.Item>
            <Form.Item name="user" label={t("用户名")} rules={[{ required: true }]}>
              <Input placeholder="api_token" />
            </Form.Item>
            <Form.Item
              name="password"
              label={t("SMTP 密码或 API token")}
              rules={mailEdit === "new" ? [{ required: true }] : undefined}
            >
              <Input.Password
                autoComplete="new-password"
                placeholder={
                  mailEdit !== "new" && mailEdit.hasPassword
                    ? t("已保存，留空保留")
                    : "cfut_..."
                }
              />
            </Form.Item>
            {mailEdit !== "new" && mailEdit.hasPassword && (
              <Form.Item name="clearPassword" valuePropName="checked">
                <Checkbox>{t("清除密码")}</Checkbox>
              </Form.Item>
            )}
            <Form.Item
              name="verifiedSenders"
              label={t("允许的发件人")}
              rules={[{ required: true, type: "array", min: 1 }]}
            >
              <Select mode="tags" tokenSeparators={[",", ";"]} />
            </Form.Item>
            <Form.Item name="assignedCompanyIds" label={t("公司")}>
              <Select
                mode="multiple"
                options={companies.data
                  ?.filter((company) => company.active)
                  .map((company) => ({ value: company.id, label: company.name }))}
              />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={mailBusy}>
              {t("保存")}
            </Button>
          </Form>
        </Modal>
      )}
      <h2>{t("告警投递渠道")}</h2>
      <Table
        rowKey="channel"
        size="small"
        loading={channels.loading}
        dataSource={channels.data ?? []}
        pagination={false}
        columns={[
          { title: t("渠道"), render: (_, r) => labels[r.channel] },
          {
            title: t("状态"),
            render: (_, r) => (
              <Tag color={r.enabled ? "green" : undefined}>
                {t(r.enabled ? "启用" : "停用")}
              </Tag>
            ),
          },
          ...(editable
            ? [
                {
                  title: t("操作"),
                  render: (_: unknown, r: Config) => (
                    <Button onClick={() => setEdit(r)}>{t("编辑")}</Button>
                  ),
                },
              ]
            : []),
        ]}
      />
      <div className="table-toolbar">
        <h3>{t("最近投递")}</h3>
        <Button onClick={deliveries.reload}>{t("刷新")}</Button>
      </div>
      <Failure error={deliveries.error} />
      <ResultTable
        rows={deliveries.data ?? []}
        loading={deliveries.loading}
        pageSize={10}
        showDetail={false}
        fields={["alertId", "channel", "state", "attempts", "updatedAt"]}
      />
      {edit && (
        <Modal
          key={edit.channel}
          title={labels[edit.channel]}
          open
          footer={null}
          onCancel={() => setEdit(undefined)}
        >
          <Form
            form={form}
            initialValues={edit}
            layout="vertical"
            onFinish={save}
            preserve={false}
          >
            <Form.Item name="enabled" label={t("启用")} valuePropName="checked">
              <Switch />
            </Form.Item>
            {email && (
              <>
                <Form.Item name="smtpId" label={t("邮件服务")}>
                  <Select
                    allowClear
                    options={mail.data?.map((s) => ({
                      value: s.id,
                      label: s.name,
                    }))}
                    onChange={() => form.setFieldValue("sender", undefined)}
                  />
                </Form.Item>
                <Form.Item name="sender" label={t("发件人")}>
                  <Select
                    options={(
                      mail.data?.find((s) => s.id === smtpId)
                        ?.verifiedSenders ?? []
                    ).map((s) => ({ value: s, label: s }))}
                  />
                </Form.Item>
                <Form.Item name="senderName" label={t("显示名称")}>
                  <Input maxLength={150} />
                </Form.Item>
              </>
            )}
            {(email || bot) && (
              <Form.Item
                name="recipient"
                label={email ? t("收件邮箱") : "Chat ID"}
              >
                <Input maxLength={254} />
              </Form.Item>
            )}
            {!email && !bot && (
              <>
                <Form.Item name="destination" label="Webhook URL">
                  <Input.Password
                    autoComplete="new-password"
                    placeholder={
                      edit.hasDestination ? t("已保存，留空保留") : "https://"
                    }
                  />
                </Form.Item>
                {edit.hasDestination && (
                  <Form.Item name="clearDestination" valuePropName="checked">
                    <Checkbox>{t("清除地址")}</Checkbox>
                  </Form.Item>
                )}
              </>
            )}
            {(http || bot) && (
              <>
                <Form.Item
                  name="credential"
                  label={bot ? "Bot Token" : "Bearer Token"}
                >
                  <Input.Password
                    autoComplete="new-password"
                    placeholder={
                      edit.hasCredential ? t("已保存，留空保留") : ""
                    }
                  />
                </Form.Item>
                {edit.hasCredential && (
                  <Form.Item name="clearCredential" valuePropName="checked">
                    <Checkbox>{t("清除凭据")}</Checkbox>
                  </Form.Item>
                )}
              </>
            )}
            <Button type="primary" htmlType="submit" loading={busy}>
              {t("保存")}
            </Button>
          </Form>
        </Modal>
      )}
    </section>
  );
}
