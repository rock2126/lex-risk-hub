import { t } from "../i18n/locale";
import type { Session } from "./Login";
import { canDelegate } from "../api/access";
import {
  App,
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tag,
} from "antd";
import { useState } from "react";
import { useResource, write, messageOf } from "../api/client";
import { Failure } from "../components/Results";
import AccessMatrix, {
  type MenuOption,
  type PermissionOption,
} from "../components/AccessMatrix";

interface Role {
  key: string;
  label: string;
  grants: string[];
  menus: string[];
  systemRole: boolean;
  revision: number;
}
export default function Roles({ session }: { session: Session }) {
  const editable = session.permissions.includes("ROLE_WRITE");
  const roles = useResource<Role[]>("/roles");
  const permissions = useResource<PermissionOption[]>("/roles/permissions");
  const menuOptions = useResource<MenuOption[]>("/roles/menus");
  const [editor, setEditor] = useState<Partial<Role>>();
  const [selectedMenus, setSelectedMenus] = useState<string[]>([]);
  const [selectedGrants, setSelectedGrants] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const { message } = App.useApp();
  const labels = new Map(permissions.data?.map((o) => [o.key, o.label]));

  function openEditor(role: Partial<Role>) {
    setEditor(role);
    setSelectedMenus(role.menus ?? []);
    setSelectedGrants(role.grants ?? []);
  }

  async function save(input: { key?: string; label: string }) {
    if (!editor) return;
    setBusy(true);
    try {
      const payload = {
        key: editor.key ?? input.key,
        label: input.label,
        grants: selectedGrants,
        menus: selectedMenus,
        revision: editor.revision ?? 0,
      };
      if (editor.key) await write("/roles/" + editor.key, "PUT", payload);
      else await write("/roles", "POST", payload);
      setEditor(undefined);
      roles.reload();
      message.success(t("角色已保存"));
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="heading">
        <h1>{t("角色权限")}</h1>
        {editable && (
          <Button
            type="primary"
            onClick={() => openEditor({ grants: [], menus: [] })}
          >
            {t("新增角色")}
          </Button>
        )}
      </div>
      <Failure
        error={roles.error || permissions.error || menuOptions.error}
      />
      <section className="panel">
        <Table
          rowKey="key"
          loading={roles.loading}
          dataSource={roles.data}
          scroll={{ x: 760 }}
          columns={[
            {
              title: t("名称"),
              dataIndex: "label",
              width: 130,
              render: (v: string) => <span style={{ whiteSpace: "nowrap" }}>{v}</span>,
            },
            {
              title: t("角色标识"),
              dataIndex: "key",
              width: 160,
              render: (v: string) => <span style={{ whiteSpace: "nowrap" }}>{v}</span>,
            },
            {
              title: t("可见菜单"),
              width: 100,
              render: (_, r: Role) => (
                <Tag color="blue" style={{ whiteSpace: "nowrap" }}>
                  {r.menus?.length ?? 0} / {menuOptions.data?.length ?? 0}
                </Tag>
              ),
            },
            {
              title: t("读/写/编辑权限"),
              render: (_, r: Role) =>
                r.grants.map((g) => (
                  <Tag
                    key={g}
                    color={g.endsWith("_WRITE") ? "gold" : undefined}
                  >
                    {labels.get(g) ?? g}
                  </Tag>
                )),
            },
            ...(editable
              ? [
                  {
                    title: t("操作"),
                    width: 150,
                    render: (_: unknown, r: Role) =>
                      r.systemRole ? (
                        <span style={{ whiteSpace: "nowrap" }}>{t("系统角色")}</span>
                      ) : !canDelegate(session, r) ? (
                        "—"
                      ) : (
                        <Space>
                          <Button onClick={() => openEditor(r)}>
                            {t("编辑")}
                          </Button>
                          <Popconfirm
                            title={t("删除此角色？")}
                            onConfirm={async () => {
                              try {
                                await write(
                                  "/roles/" + r.key + "?revision=" + r.revision,
                                  "DELETE",
                                );
                                roles.reload();
                              } catch (e) {
                                message.error(messageOf(e));
                              }
                            }}
                          >
                            <Button danger>{t("删除")}</Button>
                          </Popconfirm>
                        </Space>
                      ),
                  },
                ]
              : []),
          ]}
        />
      </section>
      {editor && (
        <Modal
          open
          centered
          width={760}
          title={editor.key ? t("编辑角色") : t("新增角色")}
          footer={null}
          onCancel={() => setEditor(undefined)}
        >
          <Form
            key={editor.key ?? "new"}
            layout="vertical"
            initialValues={editor}
            onFinish={save}
          >
            <div className="form-grid">
              <Form.Item
                name="key"
                label={t("角色标识")}
                style={{ marginBottom: 12 }}
                rules={[
                  {
                    required: true,
                    pattern: /^[A-Z][A-Z0-9_]{1,31}$/,
                    message: t("使用 2–32 位大写字母、数字或下划线"),
                  },
                ]}
              >
                <Input disabled={!!editor.key} />
              </Form.Item>
              <Form.Item
                name="label"
                label={t("角色名称")}
                style={{ marginBottom: 12 }}
                rules={[{ required: true, max: 100 }]}
              >
                <Input />
              </Form.Item>
            </div>
            <Form.Item
              label={t("菜单与读 / 写 / 编辑权限")}
              style={{ marginBottom: 14 }}
              extra={t(
                "勾选菜单即授予该菜单的查看（读）权限；勾选右侧「写/编辑」即授予对应模块的创建、编辑、处置或删除权限。",
              )}
            >
              <AccessMatrix
                session={session}
                maxHeight={260}
                menuOptions={menuOptions.data ?? []}
                permissionOptions={permissions.data ?? []}
                menus={selectedMenus}
                grants={selectedGrants}
                onChange={({ menus, grants }) => {
                  setSelectedMenus(menus);
                  setSelectedGrants(grants);
                }}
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
