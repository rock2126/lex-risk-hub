import { usePolicy } from "../api/policy";
import { t, translateAlertSummary } from "../i18n/locale";
import { useResource } from "../api/client";
import type { ProfileData } from "../pages/Profile";
import { apiUrl } from "../api/mode";
import { App } from "antd";
import { useEffect, useState, useRef } from "react";

const alarm = new URL("../assets/alarm.wav", import.meta.url).href;
const currentAlertKey = "current-risk-alert";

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
  const alertAudio = useRef<HTMLAudioElement | null>(null);
  const desktopAlert = useRef<Notification | null>(null);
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
    let stream: EventSource;
    let retry: number | undefined;
    let delay = 1000;
    let lastId = "";
    function dismissCurrentAlert() {
      notification.destroy(currentAlertKey);
      alertAudio.current?.pause();
      alertAudio.current = null;
      desktopAlert.current?.close();
      desktopAlert.current = null;
    }
    function connect() {
      const url = new URL(apiUrl("/alerts/stream"), window.location.origin);
      if (lastId) url.searchParams.set("afterId", lastId);
      stream = new EventSource(url);
      stream.addEventListener("ready", (event: MessageEvent<string>) => {
        lastId = event.lastEventId;
        delay = 1000;
        setConnection("online");
      });
      stream.addEventListener("alert", onAlert);
      stream.onerror = () => {
        setConnection("reconnecting");
        // CONNECTING retains the native retry and Last-Event-ID. CLOSED needs a new stream.
        if (stream.readyState === EventSource.CLOSED && retry === undefined) {
          retry = window.setTimeout(() => {
            retry = undefined;
            connect();
          }, delay);
          delay = Math.min(delay * 2, 30000);
        }
      };
    }
    function onAlert(message: MessageEvent<string>) {
      const alert = JSON.parse(message.data) as {
        id: number;
        summary: string;
        priority: string;
      };
      lastId = message.lastEventId || String(alert.id);
      window.dispatchEvent(new Event("risk-alert-created"));
      const config = currentPolicy.current;
      if (!config?.frontendPush) return;
      const now = Date.now();
      recent = recent.filter((time) => now - time < 60_000);
      if (recent.length >= config.stormLimitPerMin) return;
      recent.push(now);
      const href = "/alerts?status=&alertId=" + alert.id;
      dismissCurrentAlert();
      if (
        config.desktopNotify &&
        preference.current?.alertPopup &&
        document.hidden &&
        "Notification" in window &&
        Notification.permission === "granted"
      ) {
        const desktop = new Notification(t("风控告警"), {
          body: translateAlertSummary(alert.summary),
          icon: "/brand/lex-icon.png",
          tag: currentAlertKey,
        });
        desktopAlert.current = desktop;
        desktop.onclick = () => {
          window.focus();
          location.hash = href;
          desktop.close();
        };
        desktop.onclose = () => {
          if (desktopAlert.current === desktop) desktopAlert.current = null;
        };
      }
      if (config.sound && preference.current?.alertSound) {
        const audio = new Audio(alarm);
        alertAudio.current = audio;
        void audio.play().catch(() => {
          if (alertAudio.current === audio) alertAudio.current = null;
          /* Browsers require a prior user gesture for audio. */
        });
      }
      if (preference.current?.alertPopup)
        notification.open({
          key: currentAlertKey,
          message: t("风控告警"),
          description: translateAlertSummary(alert.summary),
          placement: "bottomRight",
          duration: 5,
          showProgress: true,
          pauseOnHover: false,
          onClick: () => {
            location.hash = href;
          },
        });
    }
    connect();
    return () => {
      window.clearTimeout(retry);
      stream.onerror = null;
      stream.close();
      dismissCurrentAlert();
    };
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
