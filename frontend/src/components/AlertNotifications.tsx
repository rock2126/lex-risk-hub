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
  const waiting = useRef<() => void>();
  const preference = useRef(profile.data);
  const alertAudio = useRef<HTMLAudioElement | null>(null);
  const desktopAlert = useRef<Notification | null>(null);
  useEffect(() => {
    currentPolicy.current = policy;
    preference.current = profile.data;
    if (policy && profile.data) {
      const show = waiting.current;
      waiting.current = undefined;
      show?.();
    }
  }, [policy, profile.data]);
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
    let disconnected = false;
    let noticeKey: string | undefined;
    let sequence = 0;
    function dismissCurrentAlert() {
      if (noticeKey) notification.destroy(noticeKey);
      noticeKey = undefined;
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
        if (disconnected) window.dispatchEvent(new Event("risk-stream-recovered"));
        disconnected = false;
        delay = 1000;
        setConnection("online");
      });
      stream.addEventListener("alert", onAlert);
      stream.onerror = () => {
        disconnected = true;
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
    type Notice = { id: number; summary: string; priority: string };
    function onAlert(message: MessageEvent<string>) {
      let alert: Notice;
      try {
        alert = JSON.parse(message.data);
        if (!Number.isSafeInteger(alert?.id) || typeof alert.summary !== "string") return;
      } catch {
        return;
      }
      lastId = message.lastEventId || String(alert.id);
      window.dispatchEvent(new Event("risk-alert-created"));
      if (!currentPolicy.current || !preference.current) {
        const received = Date.now();
        waiting.current = () => {
          if (Date.now() - received < 30_000) showAlert(alert);
        };
        return;
      }
      showAlert(alert);
    }
    function showAlert(alert: Notice) {
      const config = currentPolicy.current;
      if (!config?.frontendPush) return;
      const now = Date.now();
      recent = recent.filter((time) => now - time < 60_000);
      if (recent.length >= config.stormLimitPerMin) return;
      recent.push(now);
      const href = "/alerts?status=&view=detail&alertId=" + alert.id;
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
      if (preference.current?.alertPopup) {
        // A keyed update retains the previous notice's elapsed time and hover state.
        noticeKey = currentAlertKey + "-" + ++sequence;
        notification.open({
          key: noticeKey,
          message: t("风控告警"),
          description: translateAlertSummary(alert.summary),
          placement: "bottomRight",
          duration: 5,
          showProgress: true,
          pauseOnHover: false,
          onClick: () => {
            location.hash = href;
            dismissCurrentAlert();
          },
        });
      }
    }
    connect();
    return () => {
      window.clearTimeout(retry);
      stream.onerror = null;
      stream.close();
      waiting.current = undefined;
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
