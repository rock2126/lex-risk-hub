import CompanyAccess from "./admin/CompanyAccess";
import type { Session } from "./Login";
import { canDelegate } from "../api/access";
import { t } from "../i18n/locale";
import {
  App,
  Button,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
} from "antd";
import { useState } from "react";
import { write, useResource, messageOf } from "../api/client";
import { Failure } from "../components/Results";
import AccessMatrix, {
  type MenuOption,
  type PermissionOption,
} from "../components/AccessMatrix";

type RoleKey = string;
interface RoleDetail {
  key: string;
  label: string;
  systemRole: boolean;
  grants: string[];
  menus: string[];
}
interface Account {
  id: number;
  username: string;
  role: RoleKey;
  enabled: boolean;
  revision: number;
  customAccess: boolean;
  grants: string[];
  menus: string[];
}
const passwordRules = [
  { required: true, message: t("请输入密码") },
  { min: 12, message: t("密码至少 12 个字符") },
];

export function ChangePassword({
  close,
  done,
}: {
  close: () => void;
  done: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal open onCancel={close} title={t("修改密码")} footer={null}>
      <Failure error={error} />
      <Form
        layout="vertical"
        onFinish={async (data) => {
          setBusy(true);
          try {
            await write("/session/password", "PUT", {
              currentPassword: data.currentPassword,
              newPassword: data.newPassword,
            });
            done();
          } catch (e) {
            setError(messageOf(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <Form.Item
          label={t("当前密码")}
          name="currentPassword"
          rules={[{ required: true }]}
        >
          <Input.Password autoComplete="current-password" />
        </Form.Item>
        <Form.Item label={t("新密码")} name="newPassword" rules={passwordRules}>
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        <Form.Item
          name="confirm"
          label={t("再次输入新密码")}
          dependencies={["newPassword"]}
          rules={[
            { required: true },
            ({ getFieldValue }) => ({
              validator(_, value) {
                return value === getFieldValue("newPassword")
                  ? Promise.resolve()
                  : Promise.reject(new Error(t("两次密码不一致")));
              },
            }),
          ]}
        >
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        <Button htmlType="submit" type="primary" loading={busy}>
          {t("保存并重新登录")}
        </Button>
      </Form>
    </Modal>
  );
}
type Editor =
  | { kind: "create" }
  | { kind: "access" | "reset"; account: Account };
export default function Users({ session }: { session: Session }) {
  const editable = session.permissions.includes("USER_WRITE");
  const username = session.name;
  const list = useResource<Account[]>("/users");
  const roleList = useResource<RoleDetail[]>("/roles");
  const permissions = useResource<PermissionOption[]>("/roles/permissions");
  const menuOptions = useResource<MenuOption[]>("/roles/menus");
  const restricted = (role: string) => ["ADMIN", "COMPANY_READER"].includes(role);
  const roles = (roleList.data ?? []).map((r) => ({
    value: r.key,
    label: r.systemRole ? t(r.label) : r.label,
    disabled: !session.editable && restricted(r.key),
  }));
  const roleMap = new Map(roleList.data?.map((r) => [r.key, r]));
  const { message } = App.useApp();
  const [search, setSearch] = useState("");
  const [scopeId, setScopeId] = useState<number>();
  const [editor, setEditor] = useState<Editor>();
  const [selectedRole, setSelectedRole] = useState<RoleKey>("GUEST");
  const [customAccess, setCustomAccess] = useState(false);
  const [selectedMenus, setSelectedMenus] = useState<string[]>([]);
  const [selectedGrants, setSelectedGrants] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function edit(e: Editor) {
    setError("");
    setEditor(e);
    if (e.kind === "create") {
      const guest = roleMap.get("GUEST");
      const defaultRole = guest && canDelegate(session, guest) ? guest.key
        : roleList.data?.find((r) => !restricted(r.key) && canDelegate(session, r))?.key
          ?? roles.find((r) => !r.disabled && !restricted(r.value))?.value ?? "";
      const def = roleMap.get(defaultRole);
      setSelectedRole(defaultRole);
      const custom = Boolean(def && !canDelegate(session, def));
      setCustomAccess(custom);
      setSelectedMenus(custom ? [] : def?.menus ?? []);
      setSelectedGrants(custom ? [] : def?.grants ?? []);
    } else if (e.kind === "access") {
      setSelectedRole(e.account.role);
      setCustomAccess(e.account.customAccess);
      setSelectedMenus(e.account.menus ?? []);
      setSelectedGrants(e.account.grants ?? []);
    }
  }

  function handleRoleChange(nextRole: RoleKey) {
    setSelectedRole(nextRole);
    const roleDef = roleMap.get(nextRole);
    if (restricted(nextRole)) {
      setCustomAccess(false);
      setSelectedMenus(roleDef?.menus ?? []);
      setSelectedGrants(roleDef?.grants ?? []);
    } else if (roleDef && !canDelegate(session, roleDef) && !customAccess) {
      setCustomAccess(true);
      setSelectedMenus([]);
      setSelectedGrants([]);
    } else if (!customAccess) {
      setSelectedMenus(roleDef?.menus ?? []);
      setSelectedGrants(roleDef?.grants ?? []);
    }
  }

  async function save(values: {
    username?: string;
    role?: RoleKey;
    enabled?: boolean;
    password?: string;
  }) {
    if (!editor) return;
    setBusy(true);
    setError("");
    try {
      const useCustom = customAccess && !restricted(selectedRole);
      if (editor.kind === "create") {
        await write("/users", "POST", {
          ...values,
          customAccess: useCustom,
          menus: useCustom ? selectedMenus : undefined,
          grants: useCustom ? selectedGrants : undefined,
        });
      } else if (editor.kind === "access") {
        await write("/users/" + editor.account.id + "/access", "PUT", {
          role: values.role,
          enabled: values.enabled,
          customAccess: useCustom,
          menus: useCustom ? selectedMenus : undefined,
          grants: useCustom ? selectedGrants : undefined,
          revision: editor.account.revision,
        });
      } else {
        await write("/users/" + editor.account.id + "/password", "PUT", {
          password: values.password,
          revision: editor.account.revision,
        });
      }
      setEditor(undefined);
      list.reload();
      message.success(t("已保存"));
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="heading">
        <h1>{t("用户管理")}</h1>
        {editable && (
          <Button type="primary" disabled={!roleList.data || !menuOptions.data || !permissions.data}
            onClick={() => edit({ kind: "create" })}>
            {t("新增用户")}
          </Button>
        )}
      </div>
      <div className="panel">
        <Failure
          error={
            list.error ||
            roleList.error ||
            permissions.error ||
            menuOptions.error
          }
        />
        <div className="table-toolbar">
          <Input.Search
            allowClear
            style={{ maxWidth: 300 }}
            placeholder={t("用户名")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Button
            onClick={() => {
              list.reload();
              roleList.reload();
            }}
          >
            {t("刷新")}
          </Button>
        </div>
        <Table<Account>
          rowKey="id"
          loading={list.loading}
          dataSource={list.data?.filter((user) =>
            user.username.toLowerCase().includes(search.trim().toLowerCase()),
          )}
          scroll={{ x: 760 }}
          columns={[
            { title: t("用户名"), dataIndex: "username" },
            {
              title: t("角色"),
              dataIndex: "role",
              render: (r: RoleKey) =>
                roles.find((v) => v.value === r)?.label ?? r,
            },
            {
              title: t("权限模式"),
              render: (_, a) =>
                a.role === "ADMIN" ? (
                  <Tag color="purple">{t("超级管理员")}</Tag>
                ) : a.customAccess ? (
                  <Tag color="gold">{t("用户独立配置")}</Tag>
                ) : (
                  <Tag>{t("继承角色")}</Tag>
                ),
            },
            {
              title: t("可见菜单 / 写权限"),
              render: (_, a) => {
                const writeCount = (a.grants ?? []).filter((g) =>
                  g.endsWith("_WRITE"),
                ).length;
                return (
                  <Space size="small">
                    <Tag color="blue">
                      {t("菜单")} {a.menus?.length ?? 0}
                    </Tag>
                    <Tag color={writeCount > 0 ? "gold" : undefined}>
                      {writeCount > 0
                        ? `${t("写/编辑")} ${writeCount}`
                        : t("仅只读")}
                    </Tag>
                  </Space>
                );
              },
            },
            {
              title: t("状态"),
              dataIndex: "enabled",
              render: (enabled: boolean) => (
                <Tag color={enabled ? "green" : undefined}>
                  {enabled ? t("启用") : t("停用")}
                </Tag>
              ),
            },
            ...(editable
              ? [
                  {
                    title: t("操作"),
                    render: (_: unknown, a: Account) =>
                      a.username === username ? (
                        t("当前用户")
                      ) : !session.editable && (restricted(a.role) || !canDelegate(session, a)) ? (
                        "—"
                      ) : (
                        <Space>
                          {session.editable && a.role === "COMPANY_READER" && (
                            <Button onClick={() => setScopeId(a.id)}>
                              {t("公司数据权限")}
                            </Button>
                          )}
                          <Button
                            onClick={() => edit({ kind: "access", account: a })}
                          >
                            {t("编辑权限")}
                          </Button>
                          <Button
                            onClick={() => edit({ kind: "reset", account: a })}
                          >
                            {t("重置密码")}
                          </Button>
                        </Space>
                      ),
                  },
                ]
              : []),
          ]}
        />
      </div>
      {scopeId !== undefined && (
        <CompanyAccess
          id={scopeId}
          close={() => setScopeId(undefined)}
          saved={() => {
            setScopeId(undefined);
            list.reload();
          }}
        />
      )}
      {editor && (
        <Modal
          open
          centered
          width={editor.kind === "reset" ? 460 : 760}
          onCancel={() => setEditor(undefined)}
          footer={null}
          title={
            editor.kind === "create"
              ? t("新增用户")
              : editor.kind === "access"
                ? `${t("编辑权限")} · ${editor.account.username}`
                : `${t("重置密码")} · ${editor.account.username}`
          }
        >
          <Failure error={error} />
          <Form
            key={
              editor.kind === "create"
                ? "create"
                : `${editor.kind}-${editor.account.id}-${editor.account.revision}`
            }
            layout="vertical"
            initialValues={
              editor.kind === "access"
                ? { role: editor.account.role, enabled: editor.account.enabled }
                : { role: selectedRole }
            }
            onFinish={save}
          >
            {editor.kind === "create" && (
              <div
                className="form-grid"
                style={{ gridTemplateColumns: "1fr 1fr 1fr" }}
              >
                <Form.Item
                  name="username"
                  label={t("用户名")}
                  rules={[{ required: true, max: 120 }]}
                  style={{ marginBottom: 12 }}
                >
                  <Input autoComplete="off" />
                </Form.Item>
                <Form.Item
                  name="role"
                  label={t("角色")}
                  rules={[{ required: true }]}
                  style={{ marginBottom: 12 }}
                >
                  <Select options={roles} onChange={handleRoleChange} />
                </Form.Item>
                <Form.Item
                  name="password"
                  label={t("新密码")}
                  rules={passwordRules}
                  style={{ marginBottom: 12 }}
                >
                  <Input.Password autoComplete="new-password" />
                </Form.Item>
              </div>
            )}
            {editor.kind === "access" && (
              <div
                className="form-grid"
                style={{ gridTemplateColumns: "1fr auto", alignItems: "start" }}
              >
                <Form.Item
                  name="role"
                  label={t("角色")}
                  rules={[{ required: true }]}
                  style={{ marginBottom: 12 }}
                >
                  <Select options={roles} onChange={handleRoleChange} />
                </Form.Item>
                <Form.Item
                  name="enabled"
                  label={t("启用账号")}
                  valuePropName="checked"
                  style={{ marginBottom: 12 }}
                >
                  <Switch />
                </Form.Item>
              </div>
            )}
            {editor.kind === "reset" && (
              <Form.Item
                name="password"
                label={t("新密码")}
                rules={passwordRules}
              >
                <Input.Password autoComplete="new-password" />
              </Form.Item>
            )}
            {editor.kind !== "reset" && !restricted(selectedRole) && (
              <>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 12,
                    padding: "8px 12px",
                    marginBottom: 12,
                    border: "1px solid var(--line)",
                    borderRadius: 8,
                    background: "var(--panel-top)",
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 500, fontSize: 13 }}>
                      {t("单独控制该用户的可见菜单与读/写/编辑权限")}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--muted)" }}>
                      {customAccess
                        ? t("已开启独立配置：下方勾选将覆盖所属角色的默认菜单和权限。")
                        : t("关闭时默认继承所选角色的菜单与权限；开启后可为该用户单独定制。")}
                    </div>
                  </div>
                  <Switch
                    checked={customAccess}
                    disabled={Boolean(roleMap.get(selectedRole) && !canDelegate(session, roleMap.get(selectedRole)!))}
                    onChange={(checked) => {
                      setCustomAccess(checked);
                      if (!checked) {
                        const roleDef = roleMap.get(selectedRole);
                        setSelectedMenus(roleDef?.menus ?? []);
                        setSelectedGrants(roleDef?.grants ?? []);
                      }
                    }}
                  />
                </div>
                <Form.Item
                  label={t("菜单与读 / 写 / 编辑权限")}
                  style={{ marginBottom: 14 }}
                >
                  <AccessMatrix
                    session={session}
                    disabled={!customAccess}
                    maxHeight={240}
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
              </>
            )}
            <Button type="primary" htmlType="submit" loading={busy}>
              {t("保存")}
            </Button>
          </Form>
        </Modal>
      )}
    </>
  );
}
