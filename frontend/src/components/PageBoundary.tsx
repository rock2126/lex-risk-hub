import { Component, Suspense, type ReactNode } from "react";
import { t } from "../i18n/locale";
import { BubbleRing } from "./ApiRequestStatus";

export function ReloadPage({ message }: { message: string }) {
  return (
    <div className="panel reload-page" role="alert">
      <span>{message}</span>
      <button type="button" onClick={() => location.reload()}>{t("重新加载")}</button>
    </div>
  );
}

// A stale browser may request a chunk from the previous release. Keep navigation usable
// and let the operator reload explicitly, without discarding work in other pages or tabs.
export default class PageBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) return <ReloadPage message={t("页面加载失败，请重新加载。")} />;
    return (
      <Suspense
        fallback={
          <div className="api-request-status" role="status" aria-label={t("加载中…")}>
            <BubbleRing />
          </div>
        }
      >
        {this.props.children}
      </Suspense>
    );
  }
}
