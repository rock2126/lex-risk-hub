import { Tag } from "antd";
import type { ReactNode } from "react";
import { dataMode } from "../api/mode";
import type { Rule, RuleSchema, Source } from "../api/types";
import { priorities } from "../catalog";
import { language, t } from "../i18n/locale";
import RuleHelp from "../components/RuleHelp";
import {
  fieldUnit,
  fieldValue,
  ruleMeaning,
  scopeFields,
  visibleScopes,
} from "./ruleMeaning";

interface Props {
  rule: Rule;
  schema: RuleSchema;
  source?: Source;
  actions: ReactNode;
}

function DetailRow({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

export default function RuleCard({ rule, schema, source, actions }: Props) {
  const meaning = ruleMeaning(schema, rule);
  const blocked = rule.unavailableReason || (rule.sourceActive === false ? "关联数据源已停用" : "");
  const snapshot = dataMode() === "demo" && rule.triggerCount != null;
  return (
    <article className="rule-card">
      <div className="rule-card-heading">
        <h2>
          {rule.name} <RuleHelp name={rule.name} text={meaning} />
        </h2>
        <div>
          <Tag>{priorities[rule.priority]}</Tag>
          <Tag color={rule.enabled ? blocked ? "orange" : "green" : undefined}>
            {rule.enabled ? blocked ? t("暂不可计算") : t("已启用") : t("已停用")}
          </Tag>
        </div>
      </div>
      <p className="rule-source">
        {t("数据源")} · {source?.name ?? rule.dataSourceName ?? rule.dataSourceId} {source?.platform}
      </p>
      <p className="rule-meaning">{meaning}</p>
      {blocked && <p role="status">{t(blocked)}</p>}
      <dl className="rule-details">
        {rule.enabled && !blocked && rule.coverage && (
          <>
            <DetailRow label={t("监控覆盖")}>
              {t(
                {
                  READY: "可计算",
                  NO_ELIGIBLE_ACCOUNTS: "当前账户均未达到休眠期限",
                  WAITING_HISTORY: "等待成交历史",
                  MISSING_MARKS: "日初估值覆盖不完整",
                }[rule.coverage.state],
              )}
            </DetailRow>
            {rule.coverage.coveredSymbols && (
              <DetailRow label={t("可计算品种")}>
                {rule.coverage.coveredSymbols.join(", ") || "0"}
              </DetailRow>
            )}
            {!!rule.coverage.missingSymbols?.length && (
              <DetailRow label={t("缺少估值的品种")}>
                {rule.coverage.missingSymbols.join(", ")}
              </DetailRow>
            )}
            {rule.coverage.historyFrom && (
              <DetailRow label={t("成交历史起点")}>
                {rule.coverage.historyFrom}
              </DetailRow>
            )}
            {rule.coverage.readyAt && rule.coverage.state !== "READY" && (
              <DetailRow label={t("所需历史覆盖至")}>
                {rule.coverage.readyAt}
              </DetailRow>
            )}
            {rule.coverage.ageEligible != null && (
              <DetailRow label={t("达到休眠期限的账户数")}>
                {rule.coverage.ageEligible}
              </DetailRow>
            )}
            <DetailRow label={t("最近覆盖检查")}>
              {rule.coverage.checkedAt}
            </DetailRow>
          </>
        )}
        {schema.fields.map((field) => {
          const value = rule.params[field.key];
          return (
            <DetailRow
              key={field.key}
              label={language === "en" ? field.labelEn : field.labelZh}
            >
              {value == null || value === ""
                ? "—"
                : [fieldValue(field, value), fieldUnit(field)]
                    .filter(Boolean)
                    .join(" ")}
            </DetailRow>
          );
        })}
        {visibleScopes(schema, rule).map((dimension) => {
          const { name, label } = scopeFields[dimension];
          const values = rule[name] ?? [];
          return (
            <DetailRow
              key={name}
              label={values.length ? label + " (" + values.length + ")" : label}
            >
              {values.length
                ? values.map((item) => (
                    <Tag
                      key={item}
                      color={item.startsWith("!") ? "red" : undefined}
                    >
                      {item}
                    </Tag>
                  ))
                : t("全部")}
            </DetailRow>
          );
        })}
        <DetailRow label={t("提醒间隔（秒）")}>
          {rule.reportIntervalSec}
        </DetailRow>
        <DetailRow label={t("最大提醒次数")}>
          {rule.maxRemindCount || t("不限")}
        </DetailRow>
        <DetailRow label={t("指标变化时重置提醒计数")}>
          {rule.resetOnValueChange ? t("是") : t("否")}
        </DetailRow>
      </dl>
      <div className="rule-card-footer">
        <span>
          {t("版本")} {rule.revision}
        </span>
        {snapshot && (
          <>
            <span>
              {t("快照触发次数")} {rule.triggerCount?.toLocaleString(language)}
            </span>
            {rule.appliedVersion != null && (
              <span>
                {t("已应用版本")} {rule.appliedVersion}
              </span>
            )}
            {rule.updatedAt && (
              <time dateTime={rule.updatedAt}>
                {rule.updatedAt.replace("T", " ").slice(0, 19)}
              </time>
            )}
          </>
        )}
      </div>
      {actions && <div className="rule-actions">{actions}</div>}
    </article>
  );
}
