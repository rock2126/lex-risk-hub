import { t } from "../i18n/locale";
import { ApiRequestStatus } from "../components/ApiRequestStatus";
import Brand from "../components/Brand";
import LanguageSelect from "../components/LanguageSelect";
import { useState, type FormEvent } from "react";
import { ApiError, get, write, messageOf } from "../api/client";
import "./login.css";

export interface Session {
  name: string;
  role?: string;
  editable: boolean;
  permissions: string[];
  menus?: string[];
}
export default function Login({
  onLogin,
}: {
  onLogin: (session: Session) => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const data = new URLSearchParams({
      username: String(form.get("username")).trim(),
      password: String(form.get("password")),
    });
    setBusy(true);
    setError("");
    try {
      await write("/session/login", "POST", data);
      onLogin(await get<Session>("/session"));
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 401
          ? t("用户名或密码不正确")
          : messageOf(e),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="console-login">
      <ApiRequestStatus />
      <div className="login-language">
        <LanguageSelect />
      </div>
      <div className="login-wrap">
        <div className="login-brand">
          <Brand />
        </div>
        <div className="login-strap">{t("交易风控系统")}</div>
        <section className="login-card">
          <h1>{t("登录")}</h1>
          <p>{t("MT5 风控工作台")}</p>
          {error && <p role="alert">{error}</p>}
          <form onSubmit={submit}>
            <label>
              {t("用户名")}
              <input
                name="username"
                autoComplete="username"
                required
                autoFocus
              />
            </label>
            <label>
              {t("密码")}
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
              />
            </label>
            <button type="submit" disabled={busy}>
              {t("登录")}
            </button>
          </form>
        </section>
        <div className="login-foot">LEX Risk Console · {t("MT5 风控系统")}</div>
      </div>
    </main>
  );
}
