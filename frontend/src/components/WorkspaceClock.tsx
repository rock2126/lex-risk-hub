import { useEffect, useState } from "react";
import { version } from "../../package.json";
import { useResource } from "../api/client";
import { usePolicy } from "../api/policy";
import type { DataMode } from "../api/mode";
import { t } from "../i18n/locale";
export default function WorkspaceClock({
  mode,
  onModeChange,
}: {
  mode: DataMode;
  onModeChange: (mode: DataMode) => void;
}) {
  const {
    data: servers,
    reload,
    error,
  } = useResource<{ name: string; connected: boolean | number | null }[]>(
    "/sources/connections",
  );
  useEffect(() => {
    const timer = window.setInterval(reload, 15000);
    return () => window.clearInterval(timer);
  }, [reload]);
  const online = servers?.filter((server) => Boolean(server.connected)).length;
  const connected =
    servers && online !== undefined ? online + " / " + servers.length : "—";
  const policy = usePolicy();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  const format = (zone: string) =>
    now.toLocaleTimeString("en-GB", { timeZone: zone, hour12: false });
  return (
    <div className="workspace-clock">
      <div>
        {t("数据模式")}
        <select
          className="workspace-mode"
          data-mode={mode}
          value={mode}
          aria-label={t("数据模式")}
          onChange={(e) =>
            onModeChange(e.currentTarget.value === "live" ? "live" : "demo")
          }
        >
          <option value="demo">DEMO</option>
          <option value="live">LIVE</option>
        </select>
      </div>
      <div
        title={
          error ||
          servers
            ?.map((s) => s.name + " · " + t(s.connected ? "在线" : "离线"))
            .join("\n")
        }
      >
        {t("已连接服务器")} <strong>{connected}</strong>
      </div>
      <div>
        {t("服务器时间")}
        <time>{policy ? format(policy.timezone) : "—"}</time>
      </div>
      <div>
        {t("UTC 时间")}
        <time>{format("UTC")}</time>
      </div>
      <div className="workspace-version">
        LEX Risk Console {version}
        <i
          aria-hidden="true"
          data-online={Boolean(online && online === servers?.length)}
        />
      </div>
    </div>
  );
}
