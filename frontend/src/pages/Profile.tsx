import { t } from "../i18n/locale";
import { App, Button, Descriptions, Form, Input, Space, Switch } from "antd";
import { useState } from "react";
import { messageOf, useResource, write } from "../api/client";
import { Failure } from "../components/Results";
import RoleAvatar from "../components/RoleAvatar";

export interface ProfileData {
  username: string;
  role: string;
  displayName: string;
  alertPopup: boolean;
  alertSound: boolean;
  revision: number;
}
export default function Profile({
  changePassword,
}: {
  changePassword: () => void;
}) {
  const resource = useResource<ProfileData>("/session/profile");
  const { message } = App.useApp();
  const [busy, setBusy] = useState(false);
  const user = resource.data;
  return (
    <>
      <div className="heading">
        <h1>{t("个人资料")}</h1>
        <Button onClick={changePassword}>{t("修改密码")}</Button>
      </div>
      <Failure error={resource.error} retry={resource.reload} />
      {user && (
        <section className="panel">
          <Descriptions
            items={[
              { key: "username", label: t("登录名"), children: user.username },
              {
                key: "role",
                label: t("角色"),
                children: (
                  <Space size={8}>
                    <RoleAvatar role={user.role} />
                    <span>
                      {user.role === "ADMIN"
                        ? t("管理员")
                        : user.role === "BOSS"
                          ? t("老板")
                          : user.role === "OPERATOR"
                            ? t("运营")
                            : user.role === "DEVELOPER"
                              ? t("开发")
                              : user.role === "GUEST"
                                ? t("访客")
                                : user.role === "VIEWER"
                                  ? t("只读用户")
                                  : user.role}
                    </span>
                  </Space>
                ),
              },
            ]}
          />
          <Form
            layout="vertical"
            key={user.revision}
            initialValues={user}
            onFinish={async (changes) => {
              setBusy(true);
              try {
                await write("/session/profile", "PUT", {
                  ...changes,
                  revision: user.revision,
                });
                resource.reload();
                window.dispatchEvent(new Event("profile-updated"));
                message.success(t("个人资料已保存"));
              } catch (e) {
                message.error(messageOf(e));
              } finally {
                setBusy(false);
              }
            }}
          >
            <Form.Item
              name="displayName"
              label={t("显示名称")}
              rules={[{ max: 120 }]}
            >
              <Input style={{ width: "100%", maxWidth: 200 }} />
            </Form.Item>
            <Space wrap>
              <Form.Item
                name="alertPopup"
                label={t("新告警弹窗")}
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Form.Item
                name="alertSound"
                label={t("新告警提示音")}
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
            </Space>
            <div>
              <Button htmlType="submit" type="primary" loading={busy}>
                {t("保存")}
              </Button>
            </div>
          </Form>
        </section>
      )}
    </>
  );
}
