import { Button, Select, Space } from "antd";
import { useResource } from "../../api/client";
import type { Row } from "../../api/types";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";

export const allScope = '["","",""]';
interface Props {
  value: string;
  onChange: (value: string) => void;
}
export function ScopeFields({
  value,
  onChange,
  rows,
}: { rows: Row[] } & Props) {
  const scopes = rows.map((r) => [
    String(r.server ?? ""),
    String(r.group ?? ""),
    String(r.scopeBook ?? ""),
  ]);
  const keys = new Set(scopes.map((s) => JSON.stringify(s)));
  const current: string[] = JSON.parse(value || allScope);
  return (
    <Space wrap>
      {["服务器", "账户组", "A/B 分仓"].map((label, index) => {
        function replace(dimension: string) {
          return JSON.stringify(
            current.map((v, i) => (i === index ? dimension : v)),
          );
        }
        const options = [...new Set(["", ...scopes.map((s) => s[index])])]
          .sort()
          .map((v) => ({
            value: v,
            label: v
              ? index === 2
                ? v.toLowerCase() === "hybrid"
                  ? "Hybrid"
                  : v.toUpperCase()
                : v
              : t(["全部服务器", "全部账户组", "全部分仓"][index]),
            disabled: !keys.has(replace(v)),
          }));
        return (
          <Select
            key={label}
            aria-label={t(label)}
            showSearch
            optionFilterProp="label"
            value={current[index]}
            style={{ minWidth: index === 1 ? 170 : 105 }}
            options={options}
            onChange={(v) => onChange(replace(v))}
          />
        );
      })}
      {value !== allScope && !!value && (
        <Button onClick={() => onChange(allScope)}>{t("重置")}</Button>
      )}
    </Space>
  );
}
export default function ScopeSelect(props: Props) {
  const result = useResource<Row[]>("/reports/scope-options");
  return (
    <>
      <Failure error={result.error} retry={result.reload} />
      <ScopeFields {...props} rows={result.data ?? []} />
    </>
  );
}
