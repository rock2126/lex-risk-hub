import { useCallback, useState, type ReactNode } from "react";
import { RequestActivity } from "../api/client";
import { t } from "../i18n/locale";

export default function TradingPageRequests({
  children,
}: {
  children: ReactNode;
}) {
  const [pending, setPending] = useState(0);
  const track = useCallback((delta: 1 | -1) => {
    setPending((count) => count + delta);
  }, []);
  return (
    <RequestActivity.Provider value={track}>
      {pending > 0 && (
        <div
          className="trading-request-status"
          role="status"
          aria-label={t("加载中…")}
        >
          <span className="loading-bubbles" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
        </div>
      )}
      {children}
    </RequestActivity.Provider>
  );
}
