import { useState } from "react";
import { Alert, App, Button, Form, Input, Modal, Select } from "antd";
import { messageOf, write } from "../../api/client";
import { dataMode } from "../../api/mode";
import { t } from "../../i18n/locale";

type Registration = {
  intake: "api" | "mt5-manager";
  name: string;
  platform?: string;
  endpoint?: string;
  serverZone?: string;
  token?: string;
};
type Identity = { serverName: string; serverAddress: string };

export const endpointRules = () => [
  { required: true, max: 2048 },
  {
    pattern: /^https?:\/\/[^/?#@\s]+(?:\/[^?#\s]*)?$/,
    message: t("请输入不含账号、密码或查询参数的 HTTP(S) 地址"),
  },
];

export default function SourceRegistration({ reload }: { reload: () => void }) {
  const live = dataMode() === "live";
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<"test" | "save">();
  const [identity, setIdentity] = useState<Identity>();
  const [form] = Form.useForm<Registration>();
  const manager = Form.useWatch("intake", form) === "mt5-manager";
  const { message } = App.useApp();

  async function submit(test: boolean) {
    if (busy) return;
    try {
      const { intake, ...values } = await form.validateFields();
      setBusy(test ? "test" : "save");
      const path = intake === "mt5-manager" ? "/admin/sources/manager-api" : "/admin/sources";
      if (test) {
        setIdentity(undefined);
        setIdentity(await write<Identity>(path + "/test", "POST", values));
      } else {
        const result = await write<{ id: number }>(path, "POST", values);
        message.success(t("数据源已创建") + " · ID " + result.id);
        setOpen(false);
        reload();
      }
    } catch (error) {
      if (error instanceof Error) message.error(messageOf(error));
    } finally {
      setBusy(undefined);
    }
  }

  return (
    <>
      <Button type="primary" onClick={() => { setIdentity(undefined); setOpen(true); }}>
        {t("新增数据源")}
      </Button>
      <Modal
        open={open}
        title={t("新增数据源")}
        okText={t("保存")}
        confirmLoading={busy === "save"}
        okButtonProps={{ disabled: busy === "test" }}
        cancelButtonProps={{ disabled: Boolean(busy) }}
        onCancel={() => { if (!busy) setOpen(false); }}
        onOk={() => void submit(false)}
        destroyOnHidden
      >
        <Form
          form={form}
          layout="vertical"
          disabled={Boolean(busy)}
          preserve={false}
          initialValues={{ intake: "api", platform: "MT5", serverZone: "UTC" }}
          onValuesChange={() => setIdentity(undefined)}
        >
          <Form.Item name="intake" label={t("接入方式")} hidden={!live}>
            <Select options={[
              { value: "api", label: t("事件 API") },
              { value: "mt5-manager", label: "MT5 Manager API" },
            ]} />
          </Form.Item>
          <Form.Item name="name" label={t("数据源名称")}
            rules={[{ required: !manager, whitespace: true, max: 120 }]}>
            <Input maxLength={120} placeholder={manager ? t("留空使用服务器名称") : ""} />
          </Form.Item>
          {manager ? (
            <>
              <Form.Item name="endpoint" label={t("Manager API 地址")} rules={endpointRules()}>
                <Input maxLength={2048} placeholder="https://manager.example.com" />
              </Form.Item>
              <Form.Item name="serverZone" label={t("服务器时区")}
                rules={[{ required: true, whitespace: true, max: 80 }]}
                extra={t("请填写 MT5 服务器实际时区，例如 Europe/Helsinki")}>
                <Input maxLength={80} />
              </Form.Item>
              <Form.Item name="token" label={t("内部访问令牌（可选）")}>
                <Input.Password maxLength={2000} autoComplete="new-password" />
              </Form.Item>
              <Button loading={busy === "test"} onClick={() => void submit(true)}>
                {t("测试连接")}
              </Button>
              {identity && <Alert type="success" showIcon message={
                <span translate="no">{identity.serverName} · {identity.serverAddress}</span>
              } />}
            </>
          ) : (
            <>
              <Form.Item name="platform" label={t("平台")} rules={[
                { required: true, pattern: /^(?!mt4$)[a-z][a-z0-9_-]{0,15}$/i,
                  message: t("平台代码以字母开头，可含数字、下划线或连字符，不支持 MT4") },
              ]}>
                <Input maxLength={16} />
              </Form.Item>
              <Alert type="info" showIcon message={t("通过事件 API 接入此数据源")}
                description={t("保存后可在编辑窗口查看事件上报地址。")} />
            </>
          )}
        </Form>
      </Modal>
    </>
  );
}
