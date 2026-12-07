import type { CSSProperties } from "react";
import { useApiPending } from "../api/requestActivity";
import { t } from "../i18n/locale";

export function BubbleRing({ className = "" }: { className?: string }) {
  return (
    <span className={`bubble-ring ${className}`} aria-hidden="true">
      {Array.from({ length: 8 }, (_, index) => (
        <i key={index} style={{ "--bubble": index } as CSSProperties} />
      ))}
    </span>
  );
}

export function ApiRequestStatus() {
  const pending = useApiPending();
  return pending ? (
    <div className="api-request-status" role="status" aria-label={t("加载中…")}>
      <BubbleRing />
    </div>
  ) : null;
}
