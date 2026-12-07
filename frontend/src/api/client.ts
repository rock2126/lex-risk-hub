import { t } from "../i18n/locale";
import { apiUrl } from "./mode";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

export const RequestActivity = createContext<((delta: 1 | -1) => void) | null>(
  null,
);

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export const gatewayUnavailable = t("数据暂不可用");

async function response<T>(result: Response): Promise<T> {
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
  const text = await result.text();
  return text ? (JSON.parse(text) as T) : (undefined as T);
}

export function get<T>(path: string, signal?: AbortSignal) {
  return fetch(apiUrl(path), {
    signal,
    credentials: "same-origin",
    cache: "no-store",
  }).then(response<T>);
}

export async function write<T>(path: string, method: string, data?: unknown) {
  const csrf = await get<{ header: string; token: string }>("/session/csrf");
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
      body: form ? data : data === undefined ? undefined : JSON.stringify(data),
    }),
  );
}

export function useResource<T>(path: string | null) {
  const activity = useContext(RequestActivity);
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
    activity?.(1);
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
      })
      .finally(() => activity?.(-1));
    return () => controller.abort();
  }, [path, version, activity]);
  // A new query must never present the previous query as its result.
  return state.path === (path ?? undefined)
    ? { ...state, reload }
    : { data: undefined, error: undefined, loading: Boolean(path), reload };
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : t("请求失败");
