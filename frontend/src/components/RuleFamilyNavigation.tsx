import { SafetyCertificateOutlined } from "@ant-design/icons";
import type { Rule, RuleSchema } from "../api/types";
import { language, t } from "../i18n/locale";

interface Props {
  current?: number;
  schemas?: RuleSchema[];
  rules?: Rule[];
  onSelect: () => void;
}

export default function RuleFamilyNavigation({
  current,
  schemas,
  rules,
  onSelect,
}: Props) {
  if (!schemas?.length) return null;
  const counts = new Map<number, number>();
  for (const rule of rules ?? [])
    counts.set(rule.type, (counts.get(rule.type) ?? 0) + 1);
  return (
    <details className="rule-families" open>
      <summary>{t("规则类型")}</summary>
      <nav aria-label={t("规则类型")}>
        {schemas.map((schema) => (
          <a
            key={schema.type}
            href={"#/rules?type=" + schema.type}
            onClick={onSelect}
            aria-current={schema.type === current ? "page" : undefined}
          >
            <span className="rule-family-label">
              <SafetyCertificateOutlined aria-hidden="true" />
              {language === "en" ? schema.nameEn : schema.nameZh}
            </span>
            {rules && <small>{counts.get(schema.type) ?? 0}</small>}
          </a>
        ))}
      </nav>
    </details>
  );
}
