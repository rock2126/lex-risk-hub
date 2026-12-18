import { lazy, useEffect, useState } from "react";
import { ApiError, get, messageOf } from "./api/client";
import { ApiRequestStatus } from "./components/ApiRequestStatus";
import PageBoundary, { ReloadPage } from "./components/PageBoundary";
import Login, { type Session } from "./pages/Login";

const Shell = lazy(() => import("./Shell"));
export type ThemePreference = "dark" | "light" | "system";

function Workspace({ choice, setChoice, dark }: {
  dark: boolean;
  choice: ThemePreference;
  setChoice: (choice: ThemePreference) => void;
}) {
  const [session, setSession] = useState<Session | null>();
  const [error, setError] = useState("");
  useEffect(() => {
    get<Session>("/session")
      .then(setSession)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) setSession(null);
        else setError(messageOf(e));
      });
    const expire = () => setSession(null);
    window.addEventListener("session-expired", expire);
    return () => window.removeEventListener("session-expired", expire);
  }, []);
  if (error) return <ReloadPage message={error} />;
  if (session === undefined) return <ApiRequestStatus />;
  return session ? (
    <PageBoundary>
      <Shell dark={dark} session={session} logout={() => setSession(null)} themeChoice={{ value: choice, set: setChoice }} />
    </PageBoundary>
  ) : (
    <Login onLogin={setSession} />
  );
}
export default function App() {
  const [choice, setChoice] = useState<ThemePreference>(() => {
    const saved = localStorage.getItem("lex-console-theme");
    return saved === "light" || saved === "system" ? saved : "dark";
  });
  const [systemDark, setSystemDark] = useState(
    () => matchMedia("(prefers-color-scheme: dark)").matches,
  );
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const changed = () => setSystemDark(media.matches);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  const dark = choice === "system" ? systemDark : choice === "dark";
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("lex-console-theme", choice);
  }, [dark, choice]);
  return <Workspace choice={choice} setChoice={setChoice} dark={dark} />;
}
