import { App, Button, Checkbox, Input, Modal, Popover } from "antd";
import { useState } from "react";
import { messageOf, useResource, write } from "../../api/client";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";

interface Profile {
  id: number;
  name: string;
  groups: string[];
}

export default function BalanceGroups({
  groups,
  label = "组别筛选",
  error,
  retry,
  selected,
  change,
  readProfiles,
  writeProfiles,
}: {
  groups: string[];
  label?: string;
  error?: string;
  retry?: () => void;
  selected: string[];
  change: (groups: string[]) => void;
  readProfiles: boolean;
  writeProfiles: boolean;
}) {
  const [open, setOpen] = useState<"groups" | "profiles">();
  const [term, setTerm] = useState("");
  const profiles = useResource<Profile[]>(
    open === "profiles" ? "/settings/profile" : null,
  );
  const [name, setName] = useState<string>();
  const [saving, setSaving] = useState(false);
  const { message } = App.useApp();
  const visible = groups.filter((g) =>
    g.toLowerCase().includes(term.trim().toLowerCase()),
  );
  async function save() {
    if (!name?.trim() || saving) return;
    setSaving(true);
    try {
      await write("/settings/profile", "POST", {
        name: name.trim(),
        groups: selected,
      });
      setName(undefined);
      profiles.reload();
    } catch (e) {
      message.error(messageOf(e));
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className="balance-group-field">
      <span>{t(label)}</span>
      <div>
        <Popover
          trigger="click"
          placement="bottomLeft"
          open={open === "groups"}
          onOpenChange={(v) => {
            setOpen(v ? "groups" : undefined);
            setTerm("");
          }}
          content={
            <div className="balance-group-menu">
              <Failure error={error} retry={retry} />
              <div>
                <Button
                  type="link"
                  onClick={() =>
                    change([...new Set([...selected, ...visible])])
                  }
                >
                  {t("全选")}
                </Button>
                <Button type="link" onClick={() => change([])}>
                  {t("清空")}
                </Button>
              </div>
              <Input
                aria-label={t("搜索组别")}
                placeholder={t("搜索组别")}
                value={term}
                onChange={(e) => setTerm(e.target.value)}
              />
              <div className="balance-group-list">
                {visible.map((g) => (
                  <Checkbox
                    key={g}
                    checked={selected.includes(g)}
                    onChange={(e) =>
                      change(
                        e.target.checked
                          ? [...selected, g]
                          : selected.filter((x) => x !== g),
                      )
                    }
                  >
                    {g}
                  </Checkbox>
                ))}
              </div>
            </div>
          }
        >
          <Button aria-expanded={open === "groups"}>
            {selected.length
              ? t("已选组别") + " (" + selected.length + ")"
              : t("全部组别")}{" "}
            ▾
          </Button>
        </Popover>
        {readProfiles && (
          <Popover
            trigger="click"
            placement="bottomLeft"
            open={open === "profiles"}
            onOpenChange={(v) => setOpen(v ? "profiles" : undefined)}
            content={
              <div className="balance-group-menu">
                <Failure error={profiles.error} retry={profiles.reload} />
                {profiles.data?.length === 0 && (
                  <span>{t("暂无组别方案")}</span>
                )}
                {profiles.data?.map((p) => (
                  <Button
                    key={p.id}
                    onClick={() => {
                      change(
                        p.groups.filter((group) => groups.includes(group)),
                      );
                      setOpen(undefined);
                    }}
                  >
                    {p.name}
                  </Button>
                ))}
                {writeProfiles && (
                  <Button
                    disabled={!selected.length}
                    onClick={() => {
                      setOpen(undefined);
                      setName("");
                    }}
                  >
                    {t("将所选组别存为方案")}
                  </Button>
                )}
                <Button href="#/group-profiles">{t("账户组筛选方案")}</Button>
              </div>
            }
          >
            <Button aria-expanded={open === "profiles"}>{t("方案")} ▾</Button>
          </Popover>
        )}
      </div>
      <Modal
        open={name !== undefined}
        title={t("将所选组别存为方案")}
        onCancel={() => setName(undefined)}
        onOk={save}
        okText={t("保存")}
        okButtonProps={{ disabled: !name?.trim() }}
        confirmLoading={saving}
      >
        <label>
          {t("方案名称")}
          <Input
            maxLength={64}
            value={name ?? ""}
            onChange={(e) => setName(e.target.value)}
            onPressEnter={save}
          />
        </label>
      </Modal>
    </div>
  );
}
