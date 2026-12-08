import { usePolicy } from "../api/policy";
import { t } from "../i18n/locale";
import { useResource } from "../api/client";
import type { ProfileData } from "../pages/Profile";
import { apiUrl } from "../api/mode";
import { App } from "antd";
import { useEffect, useState, useRef } from "react";

const alarm = new URL("../assets/alarm.wav", import.meta.url).href;

export default function AlertNotifications() {
  const [connection, setConnection] = useState<
    "connecting" | "online" | "reconnecting"
  >("connecting");
  const profile = useResource<ProfileData>("/session/profile");
  const policy = usePolicy();
  const currentPolicy = useRef(policy);
  useEffect(() => {
    currentPolicy.current = policy;
  }, [policy]);
  const preference = useRef(profile.data);
  useEffect(() => {
    preference.current = profile.data;
  }, [profile.data]);
  useEffect(() => {
    window.addEventListener("profile-updated", profile.reload);
    return () => window.removeEventListener("profile-updated", profile.reload);
  }, [profile.reload]);
  const { notification } = App.useApp();
  useEffect(() => {
    let recent: number[] = [];
    const stream = new EventSource(apiUrl("/alerts/stream"));
    stream.addEventListener("ready", () => setConnection("online"));
    stream.onerror = () => setConnection("reconnecting");
    stream.addEventListener("alert", (message: MessageEvent<string>) => {
      const alert = JSON.parse(message.data) as {
        id: number;
        summary: string;
        priority: string;
      };
      window.dispatchEvent(new Event("risk-alert-created"));
      const config = currentPolicy.current;
      if (!config?.frontendPush) return;
      const now = Date.now();
      recent = recent.filter((time) => now - time < 60_000);
      if (recent.length >= config.stormLimitPerMin) return;
      recent.push(now);
      const href = "/alerts?status=&alertId=" + alert.id;
      if (
        config.desktopNotify &&
        preference.current?.alertPopup &&
        document.hidden &&
        "Notification" in window &&
        Notification.permission === "granted"
      ) {
        const desktop = new Notification(t("风控告警"), {
          body: alert.summary,
          icon: "/brand/lex-icon.png",
          tag: "lex-" + alert.id,
        });
        desktop.onclick = () => {
          window.focus();
          location.hash = href;
          desktop.close();
        };
      }
      if (config.sound && preference.current?.alertSound)
        void new Audio(alarm).play().catch(() => {
          /* Browsers require a prior user gesture for audio. */
        });
      if (preference.current?.alertPopup)
        notification.open({
          key: String(alert.id),
          message: t("风控告警"),
          description: alert.summary,
          placement: "bottomRight",
          duration: 6,
          showProgress: true,
          pauseOnHover: false,
          onClick: () => {
            location.hash = href;
          },
        });
    });
    return () => stream.close();
  }, [notification]);
  const online = connection === "online";
  const label = online
    ? t("已连接")
    : connection === "connecting"
      ? t("连接中")
      : t("重新连接中");
  return (
    <span
      role="status"
      className={"connection-pill " + (online ? "online" : "pending")}
      title={online ? t("告警推送已连接") : t("告警推送连接中")}
    >
      <i aria-hidden="true" />
      {label}
    </span>
  );
}
