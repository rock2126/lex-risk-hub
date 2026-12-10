import { Button } from "antd";
import { SearchOutlined } from "@ant-design/icons";
import AlertRuleName from "./AlertRuleName";
import type { RuleSchema, Source } from "../api/types";
import { queues } from "../catalog";
import { t } from "../i18n/locale";

export type AlertSearch = Record<string, string>;
const fieldKeys = [
  "source",
  "platform",
  "product",
  "ruleType",
  "ruleName",
  "alertId",
  "login",
  "priority",
  "after",
  "before",
  "symbol",
  "keyword",
];
export function readAlertSearch(search: string): AlertSearch {
  const params = new URLSearchParams(search);
  const initial: AlertSearch = {};
  for (const key of fieldKeys) {
    const value = params.get(key);
    if (value) initial[key] = value;
  }
  for (const [param, key] of [
    ["from", "after"],
    ["to", "before"],
  ]) {
    const value = params.get(param);
    if (!value || initial[key]) continue;
    const date = new Date(value);
    if (!Number.isFinite(date.valueOf())) continue;
    if (key === "before" && value.length === 10)
      date.setUTCDate(date.getUTCDate() + 1);
    initial[key] = date.toISOString().slice(0, value.length === 10 ? 16 : 19);
  }
  return initial;
}
type Props = {
  values: AlertSearch;
  sources: Source[];
  rules: RuleSchema[];
  onChange: (key: string, value: string) => void;
  onReset: () => void;
  onSearch: () => void;
};
export default function AlertFilters({
  values,
  sources,
  rules,
  onChange,
  onReset,
  onSearch,
}: Props) {
  function select(key: string, label: string, all: string, choices: [string, string][]) {
    return (
      <label className="alert-filter-field">
        <span>{t(label)}</span>
        <select aria-label={t(label)} value={values[key] || ""}
          onChange={(e) => onChange(key, e.target.value)}>
          <option value="">{t(all)}</option>
          {choices.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
      </label>
    );
  }
  function input(key: string, label: string, type = "text") {
    return (
      <label className="alert-filter-field">
        <span>{t(label)}</span>
        <input type={type} aria-label={t(label)} autoComplete="off" value={values[key] || ""}
          min={key === "before" ? values.after : undefined}
          max={key === "after" ? values.before : undefined}
          inputMode={key === "alertId" ? "numeric" : undefined}
          step={type === "datetime-local" && (values[key]?.length ?? 0) > 16 ? 1 : undefined}
          pattern={key === "alertId" ? "[0-9]+" : undefined}
          onChange={(e) => onChange(key, e.target.value)} />
      </label>
    );
  }
  return (
    <form className="alert-filters dashboard-card" onSubmit={(e) => { e.preventDefault(); onSearch(); }}>
      {select("product", "产品", "全部产品", [["HUB", "HUB"], ["RG", "RG"]])}
      {select("source", "数据源", "全部数据源", sources.map(s => [String(s.id), s.name + " (" + s.platform + ")"]))}
      {select("ruleType", "规则类型", "全部类型", rules.map(r => [String(r.type), t(r.nameZh)]))}
      {select("status", "状态", "全部状态", Object.entries(queues))}
      {input("after", "开始时间（UTC+0）", "datetime-local")}
      {input("before", "截止时间（UTC+0）", "datetime-local")}
      {input("login", "交易账号")}
      {input("alertId", "告警 ID")}
      <div className="alert-filter-field">
        <span>{t("规则名称")}</span>
        <AlertRuleName value={values.ruleName || ""} onChange={(value) => onChange("ruleName", value)}
          product={values.product} sourceId={values.source} ruleType={values.ruleType} />
      </div>
      {select("priority", "优先级", "全部优先级", [["critical", t("紧急")], ["high", t("高")], ["medium", t("中")], ["low", t("低")]])}
      <div className="alert-filter-actions">
        <Button aria-label={t("重置")} onClick={onReset}>{t("重置")}</Button>
        <Button type="primary" icon={<SearchOutlined />} htmlType="submit" aria-label={t("查询")}>{t("查询")}</Button>
      </div>
    </form>
  );
}
