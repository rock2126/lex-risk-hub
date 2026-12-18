import { Button, Checkbox, Space, Tag } from "antd";
import { t } from "../i18n/locale";
import type { Session } from "../pages/Login";

export interface MenuOption {
  key: string;
  group: string;
  label: string;
  readPermission: string;
  writePermissions: string[];
}

export interface PermissionOption {
  key: string;
  label: string;
}

export default function AccessMatrix({
  session,
  menuOptions: allMenus,
  permissionOptions: allPermissions,
  menus,
  grants,
  disabled,
  maxHeight = 280,
  onChange,
}: {
  session: Session;
  menuOptions: MenuOption[];
  permissionOptions: PermissionOption[];
  menus: string[];
  grants: string[];
  disabled?: boolean;
  maxHeight?: number;
  onChange: (next: { menus: string[]; grants: string[] }) => void;
}) {
  const permissionOptions = allPermissions.filter((p) => session.permissions.includes(p.key));
  const menuOptions = allMenus
    .filter((m) => session.editable || session.menus?.includes(m.key))
    .map((m) => ({ ...m, writePermissions: m.writePermissions.filter((p) => session.permissions.includes(p)) }));
  const menuSet = new Set(menus);
  const grantSet = new Set(grants);

  function syncReadPermissions(nextMenus: Set<string>, nextGrants: Set<string>) {
    // Ensure every visible menu has its required read permission.
    for (const option of menuOptions) {
      if (nextMenus.has(option.key)) nextGrants.add(option.readPermission);
    }
    // Ensure every write/edit permission has its required read permission.
    for (const grant of Array.from(nextGrants)) {
      if (!grant.endsWith("_WRITE")) continue;
      const read =
        grant === "LP_WRITE" || grant === "LIMIT_WRITE" || grant === "ROUTING_WRITE"
          ? "REPORT_READ"
          : grant.replace("_WRITE", "_READ");
      nextGrants.add(read);
    }
    // Remove read permissions not needed by any selected menu or write permission.
    for (const option of menuOptions) {
      const rp = option.readPermission;
      const usedByMenu = menuOptions.some(
        (m) => m.readPermission === rp && nextMenus.has(m.key),
      );
      const usedByWrite = Array.from(nextGrants).some((g) => {
        if (!g.endsWith("_WRITE")) return false;
        const needed =
          g === "LP_WRITE" || g === "LIMIT_WRITE" || g === "ROUTING_WRITE"
            ? "REPORT_READ"
            : g.replace("_WRITE", "_READ");
        return needed === rp;
      });
      if (!usedByMenu && !usedByWrite) nextGrants.delete(rp);
    }
    return {
      menus: Array.from(nextMenus).sort(),
      grants: Array.from(nextGrants).sort(),
    };
  }

  function toggleMenu(option: MenuOption, checked: boolean) {
    const nextMenus = new Set(menuSet);
    const nextGrants = new Set(grantSet);
    if (checked) {
      nextMenus.add(option.key);
      nextGrants.add(option.readPermission);
    } else {
      nextMenus.delete(option.key);
      for (const wp of option.writePermissions) {
        const stillUsed = menuOptions.some(
          (m) => m.key !== option.key && nextMenus.has(m.key) && m.writePermissions.includes(wp),
        );
        if (!stillUsed) nextGrants.delete(wp);
      }
    }
    onChange(syncReadPermissions(nextMenus, nextGrants));
  }

  function toggleWrite(option: MenuOption, checked: boolean) {
    const nextMenus = new Set(menuSet);
    const nextGrants = new Set(grantSet);
    if (checked) {
      nextMenus.add(option.key);
      nextGrants.add(option.readPermission);
      for (const wp of option.writePermissions) nextGrants.add(wp);
    } else {
      for (const wp of option.writePermissions) nextGrants.delete(wp);
    }
    onChange(syncReadPermissions(nextMenus, nextGrants));
  }

  function selectAllRead() {
    const nextMenus = new Set(menuOptions.map((m) => m.key));
    const nextGrants = new Set(menuOptions.map((m) => m.readPermission));
    onChange(syncReadPermissions(nextMenus, nextGrants));
  }

  function selectAllFull() {
    const nextMenus = new Set(menuOptions.map((m) => m.key));
    const nextGrants = new Set(permissionOptions.map((p) => p.key));
    onChange(syncReadPermissions(nextMenus, nextGrants));
  }

  function clearAll() {
    onChange({ menus: [], grants: [] });
  }

  const grouped = menuOptions.reduce<Record<string, MenuOption[]>>((acc, item) => {
    (acc[item.group] ??= []).push(item);
    return acc;
  }, {});

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {!disabled && (
        <Space wrap size="small">
          <Button size="small" onClick={selectAllRead}>
            {t("全部菜单只读")}
          </Button>
          <Button size="small" onClick={selectAllFull}>
            {t("全部菜单读/写/编辑")}
          </Button>
          <Button size="small" onClick={clearAll}>
            {t("清空")}
          </Button>
          <Tag color="blue">
            {t("已选菜单")} {menuSet.size} / {menuOptions.length}
          </Tag>
        </Space>
      )}
      <div
        style={{
          maxHeight,
          overflowY: "auto",
          border: "1px solid var(--line)",
          borderRadius: 6,
          padding: 12,
          display: "flex",
          flexDirection: "column",
          gap: 12,
        }}
      >
        {Object.entries(grouped).map(([group, items]) => (
          <div key={group}>
            <div
              style={{
                fontWeight: 600,
                marginBottom: 6,
                opacity: 0.85,
                fontSize: 12,
              }}
            >
              {t(group)}
            </div>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fill, minmax(250px, 1fr))",
                gap: "6px 12px",
              }}
            >
              {items.map((item) => {
                const readable = menuSet.has(item.key);
                const hasWrite = item.writePermissions.length > 0;
                const writable =
                  hasWrite && item.writePermissions.every((wp) => grantSet.has(wp));
                return (
                  <div
                    key={item.key}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 8,
                      padding: "4px 8px",
                      borderRadius: 4,
                      background: readable
                        ? "color-mix(in srgb, var(--accent) 12%, var(--panel))"
                        : "var(--panel-top)",
                    }}
                  >
                    <Checkbox
                      disabled={disabled}
                      checked={readable}
                      onChange={(e) => toggleMenu(item, e.target.checked)}
                    >
                      {t(item.label)}
                    </Checkbox>
                    {hasWrite ? (
                      <Checkbox
                        disabled={disabled}
                        checked={writable}
                        onChange={(e) => toggleWrite(item, e.target.checked)}
                      >
                        <span style={{ fontSize: 12 }}>{t("写/编辑")}</span>
                      </Checkbox>
                    ) : (
                      <span style={{ fontSize: 12, opacity: 0.45 }}>
                        {t("只读")}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
