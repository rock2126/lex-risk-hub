import { Alert, AutoComplete, Button, Checkbox, Form, Input, Modal, Select } from "antd";
import { useState } from "react";
import type { Source } from "../api/types";
import { write, messageOf } from "../api/client";
import { Failure } from "../components/Results";
import { t } from "../i18n/locale";
import { dataMode } from "../api/mode";

interface SourceDraft {
  name: string;
  platform: string;
  active: boolean;
  intake: "api" | "mt5-manager";
  endpoint: string;
  token?: string;
  serverZone: string;
}

export default function SourceEditor({
  source,
  close,
  saved,
}: {
  source?: Source;
  close: () => void;
  saved: (id: number) => void;
}) {
  const [form] = Form.useForm<SourceDraft>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [identity, setIdentity] = useState<{ serverName: string; serverAddress: string }>();
  const intake = Form.useWatch("intake", form) ?? (source?.intake === "mt5-manager" ? "mt5-manager" : "api");
  const manager = intake === "mt5-manager";
  async function probe() {
    setBusy(true);
    setError("");
    setIdentity(undefined);
    try {
      const draft = await form.validateFields(["endpoint", "serverZone"]);
      const result = await write<{ serverName: string; serverAddress: string }>(
        "/admin/sources/manager-api/test", "POST", { ...draft, token: form.getFieldValue("token") },
      );
      setIdentity(result);
      if (!form.getFieldValue("name")) form.setFieldValue("name", "MT5 Manager API · " + result.serverName);
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  async function save(draft: SourceDraft) {
    setBusy(true);
    setError("");
    try {
      if (source) {
        await write("/admin/sources/" + source.id, "PUT", {
          name: draft.name.trim(),
          active: draft.active,
          revision: source.revision,
        });
        saved(source.id);
      } else if (manager) {
        const result = await write<{ id: number }>("/admin/sources/manager-api", "POST", {
          name: draft.name?.trim(), endpoint: draft.endpoint.trim(),
          token: draft.token, serverZone: draft.serverZone,
        });
        saved(result.id);
      } else {
        const result = await write<{ id: number }>("/admin/sources", "POST", {
          name: draft.name.trim(),
          platform: draft.platform,
        });
        saved(result.id);
      }
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      open
      title={source ? t("编辑数据源") : t("新增数据源")}
      onCancel={busy ? undefined : close}
      footer={
        <Button type="primary" loading={busy} onClick={() => form.submit()}>
          {t("保存")}
        </Button>
      }
    >
      <Failure error={error} />
      <Form
        form={form}
        layout="vertical"
        onFinish={save}
        initialValues={source ? {
          ...source, intake: source.intake === "mt5-manager" ? "mt5-manager" : "api",
          endpoint: source.managerEndpoint,
        } : { platform: "MT5", intake: "api", endpoint: "https://api.chenwei1996.com", serverZone: "Europe/Helsinki" }}
        onValuesChange={(changed) => {
          if ("endpoint" in changed || "token" in changed || "intake" in changed) setIdentity(undefined);
        }}
      >
        {!source && <Form.Item label={t("接入方式")} name="intake">
          <Select options={[
            { value: "api", label: t("事件 API 推送") },
            ...(dataMode() === "live" ? [{ value: "mt5-manager", label: "MT5 Manager API" }] : []),
          ]} />
        </Form.Item>}
        {manager && <>
          <Form.Item label={t("Manager API 地址")} name="endpoint" rules={[{ required: true, type: "url" }]}>
            <Input disabled={!!source} placeholder="https://api.chenwei1996.com" />
          </Form.Item>
          {!source && <Form.Item label={t("内部访问令牌（可选）")} name="token">
            <Input.Password autoComplete="new-password" />
          </Form.Item>}
          <Form.Item label={t("服务器时区")} name="serverZone" rules={[{ required: true }]}>
            <Input disabled={!!source} placeholder="Europe/Helsinki" />
          </Form.Item>
          {!source && <Button loading={busy} onClick={probe}>{t("测试连接")}</Button>}
          {(identity || source?.serverName) && <Alert type="success" style={{ marginTop: 12 }}
            message={t("服务器名称") + ": " + (identity?.serverName ?? source?.serverName)}
            description={identity?.serverAddress ?? source?.serverAddress} />}
        </>}
        <Form.Item
          label={t("名称")}
          name="name"
          rules={[{ required: !manager, whitespace: !manager, max: 120 }]}
        >
          <Input maxLength={120} />
        </Form.Item>
        <Form.Item
          label={t("平台")}
          name="platform"
          rules={[{ required: true }]}
        >
          <AutoComplete
            maxLength={16}
            disabled={!!source || manager}
            options={[{ value: "MT5" }]}
          />
        </Form.Item>
        {source && (
          <Form.Item name="active" valuePropName="checked">
            <Checkbox>{t("启用")}</Checkbox>
          </Form.Item>
        )}
        {(!source || source.intake === "api" || manager) && (
          <p>{manager ? t("批量采集账户、持仓和挂单，实时推送触发更新；服务器名称由 Manager API 自动读取。") : t("通过事件 API 接入此数据源")}</p>
        )}
      </Form>
    </Modal>
  );
}
