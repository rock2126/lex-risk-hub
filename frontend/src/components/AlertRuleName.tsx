import { DownOutlined } from "@ant-design/icons";
import { AutoComplete } from "antd";
import { useResource } from "../api/client";
import { t } from "../i18n/locale";

interface Props {
  value?: string;
  onChange?: (value: string) => void;
  product?: string;
  sourceId?: string | number;
  ruleType?: string | number;
  id?: string;
}

export default function AlertRuleName({ value, onChange, product, sourceId, ruleType, id }: Props) {
  const query = new URLSearchParams();
  if (product) query.set("product", product);
  if (sourceId) query.set("source", String(sourceId));
  if (ruleType) query.set("ruleType", String(ruleType));
  const names = useResource<string[]>("/alerts/rule-names?" + query);
  return (
    <AutoComplete
      id={id}
      aria-label={t("规则名称")}
      allowClear
      value={value ?? ""}
      placeholder={t("全部规则名称")}
      onChange={onChange}
      options={(names.data ?? []).map((name) => ({ value: name }))}
      filterOption={(input, option) =>
        Boolean(option?.value.toLowerCase().includes(input.trim().toLowerCase()))
      }
      defaultActiveFirstOption={false}
      popupMatchSelectWidth={false}
      classNames={{ popup: { root: "full-label-popup" } }}
      notFoundContent={names.loading ? null : names.error || t("暂无数据")}
      suffixIcon={<DownOutlined />}
    />
  );
}
