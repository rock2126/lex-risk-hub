import NotificationChannels from "./NotificationChannels";
import Companies, { companyPath, type Company } from "./Companies";
import { useState } from "react";
import { App, Button, Form, Input, InputNumber, Spin, Switch } from "antd";
import { useResource, write, messageOf } from "../../api/client";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import "./policySettings.css";

import type { Policy } from "../../api/policy";
export default function PolicySettings({
  editable = true,
  mailEditable = editable,
}: {
  editable?: boolean;
  mailEditable?: boolean;
}) {
  const policy = useResource<Policy>("/admin/policy");
  const companies = useResource<Company[]>(mailEditable ? companyPath : null);
  const [busy, setBusy] = useState(false);
  const { message } = App.useApp();
  async function save(values: Policy) {
    setBusy(true);
    try {
      await write("/admin/policy", "PUT", {
        ...values,
        revision: policy.data!.revision,
      });
      policy.reload();
      window.dispatchEvent(new Event("policy-updated"));
      message.success(t("已保存"));
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="policy-settings-page">
      <div className="console-heading">
        <h1>{t("功能开关")}</h1>
      </div>
      <Failure error={policy.error} retry={policy.reload} />
      {policy.loading ? (
        <Spin />
      ) : (
        policy.data && (
          <Form
            key={policy.data.revision}
            className="panel policy-settings-form"
            disabled={!editable || busy}
            layout="vertical"
            initialValues={policy.data}
            onFinish={save}
          >
            <h2>{t("运行设置")}</h2>
            <div className="form-grid">
              <Form.Item
                name="timezone"
                label={t("显示时区")}
                rules={[{ required: true }]}
              >
                <Input />
              </Form.Item>
              <Form.Item
                name="refreshSec"
                label={t("刷新间隔（秒）")}
                rules={[{ required: true }]}
              >
                <InputNumber min={1} max={86400} precision={0} style={{ width: "100%" }} />
              </Form.Item>
              <Form.Item
                name="retentionDays"
                label={t("告警在线保留天数")}
                tooltip={t("按接收时间计算，保留审计记录和原始演示数据")}
                rules={[{ required: true }]}
              >
                <InputNumber min={1} max={3650} precision={0} style={{ width: "100%" }} />
              </Form.Item>
              <Form.Item
                name="stormLimitPerMin"
                label={t("每分钟通知上限")}
                rules={[{ required: true }]}
              >
                <InputNumber min={1} max={10000} precision={0} style={{ width: "100%" }} />
              </Form.Item>
            </div>
            <h2>{t("通知")}</h2>
            <div className="policy-notification-settings">
              {(
                [
                  ["frontendPush", "网页推送"],
                  ["sound", "提示音"],
                  ["desktopNotify", "桌面通知"],
                ] as const
              ).map(([key, label]) => {
                const labelId = `policy-notification-${key}`;
                return (
                  <div className="policy-notification-setting" key={key}>
                    <span id={labelId}>{t(label)}</span>
                    <Form.Item name={key} valuePropName="checked" noStyle>
                      <Switch aria-labelledby={labelId} />
                    </Form.Item>
                  </div>
                );
              })}
            </div>
            <Button type="primary" htmlType="submit" loading={busy} disabled={!editable}>
              {t("保存")}
            </Button>
          </Form>
        )
      )}
      {mailEditable && <Companies list={companies} />}
      <NotificationChannels editable={editable} mailEditable={mailEditable} companies={companies.data} />
    </div>
  );
}
