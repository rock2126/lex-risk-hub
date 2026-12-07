import { AutoComplete, Button, Checkbox, Form, Input, Modal } from "antd";
import { useState } from "react";
import type { Source } from "../api/types";
import { write, messageOf } from "../api/client";
import { Failure } from "../components/Results";
import { t } from "../i18n/locale";

interface SourceDraft {
  name: string;
  platform: string;
  active: boolean;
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
        initialValues={source ?? { platform: "MT5" }}
      >
        <Form.Item
          label={t("名称")}
          name="name"
          rules={[{ required: true, whitespace: true, max: 120 }]}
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
            disabled={!!source}
            options={[{ value: "MT5" }]}
          />
        </Form.Item>
        {source && (
          <Form.Item name="active" valuePropName="checked">
            <Checkbox>{t("启用")}</Checkbox>
          </Form.Item>
        )}
        <p>{t("通过事件 API 接入此数据源")}</p>
      </Form>
    </Modal>
  );
}
