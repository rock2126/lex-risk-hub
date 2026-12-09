import { language, t } from "../i18n/locale";
import "./brand.css";

export default function Brand({ sidebar = false }: { sidebar?: boolean }) {
  const name = t("风控工作台");
  return (
    <div
      className="lex-brand"
      role="img"
      aria-label={
        sidebar
          ? name
          : language === "zh"
            ? "LEX Risk Console · 风控工作台"
            : "LEX Risk Console"
      }
    >
      <img src="/brand/lex-mark.svg" alt="" />
      <span className="lex-brand-copy">
        {sidebar ? (
          <strong>{name}</strong>
        ) : (
          <>
            <strong>
              LEX <span>Risk Console</span>
            </strong>
            {language === "zh" && <small>{name}</small>}
          </>
        )}
      </span>
    </div>
  );
}
