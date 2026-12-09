import { useState } from "react";
import {
  App,
  Button,
  Checkbox,
  Form,
  Input,
  Modal,
  Select,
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
const labels: Record<string, string> = {
  email: "Email",
  http: "HTTP",
  telegram: "Telegram",
  lark: "Lark",
  slack: "Slack",
  teams: "Microsoft Teams",
};
export default function NotificationChannels({ editable = true }: { editable?: boolean }) {
  const root = "/admin/channels";
  const channels = useResource<Config[]>(root);
  const mail = useResource<
    { id: number; name: string; verifiedSenders: string[] }[]
  >("/admin/mail-services");
  const deliveries = useResource<Row[]>(root + "/deliveries");
  const [edit, setEdit] = useState<Config>(),
    [busy, setBusy] = useState(false);
  const [form] = Form.useForm<Changes>();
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
  const email = edit?.channel === "email",
    bot = edit?.channel === "telegram",
    http = edit?.channel === "http";
  return (
    <section className="panel">
      <h2>{t("告警投递渠道")}</h2>
      <Failure error={channels.error ?? mail.error} />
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
