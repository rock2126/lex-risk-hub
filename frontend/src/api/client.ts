import { t } from "../i18n/locale";
import { apiUrl } from "./mode";
import { useCallback, useEffect, useRef, useState } from "react";
import { trackRequest } from "./requestActivity";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function checked(result: Response) {
  if (!result.ok) {
    const problem = await result.json().catch(() => ({}));
    if (result.status === 503 && problem.code === "SNAPSHOT_UNCONFIGURED")
      throw new ApiError(503, t("MT5 快照尚未配置，请联系管理员在实时数据源中配置连接。"));
    if (result.status === 503 && problem.code === "SNAPSHOT_DISABLED")
      throw new ApiError(503, t("MT5 快照已停用，请联系管理员检查实时数据源。"));
    if (result.status >= 500)
      throw new ApiError(result.status, t("服务遇到了一点问题，请稍后重试"));
    if (result.status === 401)
      window.dispatchEvent(new Event("session-expired"));
    throw new ApiError(
      result.status,
      problem.detail ||
        problem.message ||
        {
          401: t("请重新登录"),
          403: t("没有执行权限"),
          409: t("记录已更新，请刷新后重试"),
        }[result.status] ||
        `请求失败（${result.status}）`,
    );
  }
  return result;
}

async function response<T>(result: Response): Promise<T> {
  const text = await (await checked(result)).text();
  return text ? (JSON.parse(text) as T) : (undefined as T);
}

function read<T>(path: string, signal?: AbortSignal) {
  return fetch(apiUrl(path), {
    signal,
    credentials: "same-origin",
    cache: "no-store",
  }).then(response<T>);
}

export function get<T>(path: string, signal?: AbortSignal) {
  return trackRequest(() => read<T>(path, signal));
}

export function write<T>(path: string, method: string, data?: unknown) {
  return trackRequest(async () => {
    const csrf = await read<{ header: string; token: string }>("/session/csrf");
    const form = data instanceof URLSearchParams;
    return response<T>(
      await fetch(apiUrl(path), {
        method,
        credentials: "same-origin",
        headers: {
          [csrf.header]: csrf.token,
          "Content-Type": form
            ? "application/x-www-form-urlencoded"
            : "application/json",
        },
        body: form
          ? data
          : data === undefined
            ? undefined
            : JSON.stringify(data),
      }),
    );
  });
}

export function downloadCsv(url: URL) {
  return trackRequest(async () => {
    const result = await checked(await fetch(url, { cache: "no-store" }));
    const blob = await result.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download =
      result.headers
        .get("Content-Disposition")
        ?.match(/filename="([^"]+)"/i)?.[1] ?? "report.csv";
    try {
      link.click();
    } finally {
      URL.revokeObjectURL(link.href);
    }
  });
}

export const reconnectingMessage = () => t("网络连接中断，正在重试…");
export const unavailableMessage = () => t("连接暂时中断，部分数据无法显示。");

export function useResource<T>(path: string | null) {
  const [version, setVersion] = useState(0);
  const active = useRef<AbortController | null>(null);
  const [state, setState] = useState<{
    path?: string;
    data?: T;
    error?: string;
    loading: boolean;
  }>({ path: path ?? undefined, loading: Boolean(path) });
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  // A slow request can span several automatic refresh intervals.
  const refreshIfIdle = useCallback(() => {
    if (!active.current) reload();
  }, [reload]);
  // Discard stale revisions after a mutation, even if a previous GET is still in flight.
  const invalidate = useCallback(() => {
    active.current?.abort();
    setState({ loading: true });
    reload();
  }, [reload]);
  useEffect(() => {
    if (!path) {
      setState((prev) =>
        prev.path === undefined && !prev.loading ? prev : { loading: false },
      );
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setState((prev) =>
      prev.path === path && (prev.data !== undefined || prev.loading)
        ? prev
        : { path, loading: true },
    );
    const resource = path;
    let retryTimer: number | undefined;
    let retries = 0;
    function retry() {
      if (retryTimer === undefined || controller.signal.aborted) return;
      window.clearTimeout(retryTimer);
      retryTimer = undefined;
      void load();
    }
    async function load() {
      try {
        const data = await get<T>(resource, controller.signal);
        if (!controller.signal.aborted) {
          active.current = null;
          setState({ path: resource, loading: false, data });
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        const temporary = error instanceof TypeError ||
          (error instanceof ApiError && [502, 504].includes(error.status));
        if (temporary && retries < 3) {
          setState({ path: resource, loading: false, error: reconnectingMessage() });
          retryTimer = window.setTimeout(retry, 3000 * 2 ** retries++);
        } else {
          active.current = null;
          setState({
            path: resource,
            loading: false,
            error: temporary ? unavailableMessage() : messageOf(error),
          });
        }
      }
    }
    // Only idempotent reads use this recovery path. Mutations require a user decision.
    window.addEventListener("online", retry);
    window.addEventListener("risk-stream-recovered", retry);
    void load();
    return () => {
      controller.abort();
      active.current = null;
      window.clearTimeout(retryTimer);
      window.removeEventListener("online", retry);
      window.removeEventListener("risk-stream-recovered", retry);
    };
  }, [path, version]);
  // A new query must never present the previous query as its result.
  return state.path === (path ?? undefined)
    ? { ...state, reload, invalidate, refreshIfIdle }
    : { data: undefined, error: undefined, loading: Boolean(path), reload, invalidate, refreshIfIdle };
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : t("请求失败");
