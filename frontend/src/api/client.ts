import { t } from "../i18n/locale";
import { apiUrl } from "./mode";
import { useCallback, useEffect, useState } from "react";
import { trackRequest } from "./requestActivity";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export const gatewayUnavailable = t("数据暂不可用");

async function checked(result: Response) {
  if (!result.ok) {
    if (result.status === 502) throw new ApiError(502, gatewayUnavailable);
    const problem = await result.json().catch(() => ({}));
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

export function useResource<T>(path: string | null) {
  const [version, setVersion] = useState(0);
  const [state, setState] = useState<{
    path?: string;
    data?: T;
    error?: string;
    loading: boolean;
  }>({ loading: true });
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  useEffect(() => {
    if (!path) {
      setState({ loading: false });
      return;
    }
    const controller = new AbortController();
    setState((prev) =>
      prev.path === path && prev.data !== undefined
        ? { ...prev, error: undefined }
        : { path, loading: true },
    );
    get<T>(path, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted)
          setState({ path, loading: false, data });
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          setState((prev) =>
            error instanceof ApiError &&
            error.status === 502 &&
            prev.path === path &&
            prev.data !== undefined
              ? { ...prev, loading: false }
              : { path, loading: false, error: error.message },
          );
      });
    return () => controller.abort();
  }, [path, version]);
  // A new query must never present the previous query as its result.
  return state.path === (path ?? undefined)
    ? { ...state, reload }
    : { data: undefined, error: undefined, loading: Boolean(path), reload };
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : t("请求失败");
