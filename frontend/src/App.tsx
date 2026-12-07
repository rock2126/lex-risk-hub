import TradingPageTitle from "./components/TradingPageTitle";
import BalanceReport from "./pages/analytics/BalanceReport";
import DealerRouting from "./pages/analytics/DealerRouting";
import DealerPeriodReport from "./pages/analytics/DealerPeriodReport";
import DealerSymbolRisk from "./pages/analytics/DealerSymbolRisk";
import NopOverview from "./pages/analytics/NopOverview";
import ClientOverview from "./pages/analytics/ClientOverview";
import type { Rule, RuleSchema } from "./api/types";
import { TradingReportContext } from "./components/Results";
import Brand from "./components/Brand";
import RuleFamilyNavigation from "./components/RuleFamilyNavigation";
import Routing from "./pages/admin/Routing";
import { t } from "./i18n/locale";
import Liquidity from "./pages/Liquidity";
import Roles from "./pages/Roles";
import { canOpen } from "./api/access";
import LiveAccount from "./pages/LiveAccount";
import Profile from "./pages/Profile";
import EngineStatus from "./pages/EngineStatus";
import Support from "./pages/Support";
import Login, { type Session } from "./pages/Login";
import Users, { ChangePassword } from "./pages/Users";

import { changeMode, dataMode, type DataMode } from "./api/mode";
import { Tabs as LedgerTabs } from "antd";
import { NavigationIcon } from "./components/NavigationIcon";
import LiveReport, { LiveEndOfDay, liveReports } from "./pages/LiveReport";
import {
  Alert,
  App as AntApp,
  Button,
  ConfigProvider,
  Drawer,
  Dropdown,
  Menu,
  Spin,
  theme,
} from "antd";
import {
  DownOutlined,
  LogoutOutlined,
  MenuOutlined,
  UserOutlined,
} from "@ant-design/icons";
import WorkspaceClock from "./components/WorkspaceClock";
import { WorkspaceNavigation, areaFor } from "./components/WorkspaceNavigation";
import LanguageSelect from "./components/LanguageSelect";
import { language } from "./i18n/locale";
import enUS from "antd/locale/en_US";
import zhCN from "antd/locale/zh_CN";
import { createContext, useContext, useEffect, useState } from "react";
import { ApiError, get, messageOf, useResource, write } from "./api/client";
import { groups, titles } from "./catalog";
import TradingAccounts from "./pages/TradingAccounts";
import ProductDirectory from "./pages/ProductDirectory";
import Reports from "./pages/Reports";
import Dashboard from "./pages/Dashboard";
import Rules from "./pages/Rules";
import Alerts from "./pages/Alerts";
import Settings from "./pages/Settings";
import SymbolCategories from "./pages/SymbolCategories";
import Sources from "./pages/Sources";
import AlertNotifications from "./components/AlertNotifications";
import Audit from "./pages/Audit";
import Companies from "./pages/admin/Companies";
import MailServices from "./pages/admin/MailServices";
import PolicySettings from "./pages/admin/PolicySettings";

type ThemePreference = "dark" | "light" | "system";
const ThemeChoice = createContext<{
  value: ThemePreference;
  set: (value: ThemePreference) => void;
}>({ value: "dark", set: () => {} });

const sharedLiveRoutes = new Set([
  "hub-account",
  "sources",
  "rules",
  "alerts",
  "category",
  "audit",
  "dashboard",
  "hub-abadmin",
  "liquidity",
  "engine",
  "group-profiles",
  "users",
  "roles",
  "company",
  "email",
  "settings",
]);
function Shell({ session, logout }: { session: Session; logout: () => void }) {
  const themeChoice = useContext(ThemeChoice);
  const readRoute = () => {
    const route =
      location.hash.slice(2) ||
      (canOpen(session, "dashboard") ? "dashboard" : "profile");
    const aliases: Record<string, string> = {
      me: "profile",
      symcat: "category",
      account: "accounts",
      operlog: "audit",
      datasource: "sources",
    };
    const [path, search] = route.split("?");
    return (aliases[path] ?? path) + (search === undefined ? "" : "?" + search);
  };
  const [locationRoute, setRoute] = useState(readRoute);
  const [route, routeSearch = ""] = locationRoute.split("?");
  const ruleType = Number(new URLSearchParams(routeSearch).get("type")) || 1;
  const [menuOpen, setMenuOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem("lex:nav-collapsed") === "true",
  );
  const { message } = AntApp.useApp();
  const [changingPassword, setChangingPassword] = useState(false);
  useEffect(() => {
    const sync = () => {
      setRoute(readRoute());
      setMenuOpen(false);
    };
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  useEffect(() => {
    document.title = (titles[route] || t("页面不存在")) + " · LEX Risk Console";
  }, [route]);
  const mode = dataMode();
  function navigationFor(target: DataMode) {
    return groups
      .map((group) => ({
        ...group,
        items: group.items.filter(
          ([key]) =>
            canOpen(session, key) &&
            (target === "demo"
              ? !["mt5-orders", "mt5-deals"].includes(key)
              : Boolean(liveReports[key]) || sharedLiveRoutes.has(key)),
        ),
      }))
      .filter((group) => group.items.length);
  }
  const navigation = navigationFor(mode);
  function switchWorkspace(target: DataMode) {
    if (target === mode) return;
    const routes = navigationFor(target).flatMap((g) =>
      g.items.map(([key]) => key),
    );
    const destination =
      route === "profile" || route === "support" || routes.includes(route)
        ? route
        : (routes.find((key) => areaFor(key) === areaFor(route)) ??
          routes[0] ??
          "profile");
    // Alert and report filters can refer to an identity specific to the previous database.
    changeMode(
      target,
      destination === route && route === "rules" ? locationRoute : destination,
    );
  }
  const routes = navigation.flatMap((g) => g.items.map(([key]) => key));
  const showRuleNavigation =
    areaFor(route) === "rg" && routes.includes("rules");
  const ruleSchemas = useResource<RuleSchema[]>(
    showRuleNavigation ? "/rules/schemas" : null,
  );
  const rules = useResource<Rule[]>(showRuleNavigation ? "/rules" : null);
  const tabs = <WorkspaceNavigation route={route} routes={routes} />;
  const activeGroups = navigation
    .map((g) => ({
      ...g,
      items: g.items.filter(
        ([key]) => key !== "settings" && areaFor(key) === areaFor(route),
      ),
    }))
    .filter((g) => g.items.length);
  const menu = (
    <>
      <div className="brand">
        <Brand sidebar />
      </div>
      <div className="sidebar-navigation">
        {activeGroups.map((group) => {
          const ruleIndex = group.items.findIndex(([key]) => key === "rules");
          const renderMenu = (items: typeof group.items, heading?: string) => {
            if (!items.length) return null;
            const entries = items.map(([key, label]) => ({
              key,
              label,
              icon: <NavigationIcon route={key} />,
            }));
            return (
              <Menu
                mode="inline"
                inlineIndent={14}
                selectedKeys={[route]}
                onClick={({ key }) => {
                  location.hash = "/" + key;
                  setMenuOpen(false);
                }}
                items={
                  heading
                    ? [
                        {
                          key: heading,
                          type: "group",
                          label: heading,
                          children: entries,
                        },
                      ]
                    : entries
                }
              />
            );
          };
          return (
            <div key={group.title}>
              {renderMenu(
                ruleIndex < 0
                  ? group.items
                  : group.items.slice(0, ruleIndex + 1),
                group.title,
              )}
              {ruleIndex >= 0 && (
                <>
                  <RuleFamilyNavigation
                    schemas={ruleSchemas.data}
                    rules={rules.data}
                    current={route === "rules" ? ruleType : undefined}
                    onSelect={() => setMenuOpen(false)}
                  />
                  {renderMenu(group.items.slice(ruleIndex + 1))}
                </>
              )}
            </div>
          );
        })}
      </div>
      <WorkspaceClock mode={mode} onModeChange={switchWorkspace} />
    </>
  );
  let page;
  if (!canOpen(session, route))
    page = <Alert message={t("没有执行权限")} type="warning" />;
  else
    switch (route) {
      case "hub-balance":
        page = (
          <BalanceReport
            readProfiles={session.permissions.includes("SETTING_READ")}
            writeProfiles={session.permissions.includes("SETTING_WRITE")}
          />
        );
        break;
      case "liquidity":
        page = (
          <Liquidity editable={session.permissions.includes("LP_WRITE")} />
        );
        break;
      case "company":
        page = <Companies />;
        break;
      case "email":
        page = <MailServices />;
        break;
      case "settings":
        page = <PolicySettings />;
        break;
      case "roles":
        page = <Roles />;
        break;
      case "dashboard":
        page = <Dashboard openAlerts={canOpen(session, "alerts")} />;
        break;
      case "accounts":
        page = <TradingAccounts canSeeAlerts={canOpen(session, "alerts")} />;
        break;
      case "products":
        page = <ProductDirectory />;
        break;
      case "rules":
        page = (
          <Rules
            key={ruleType}
            list={rules}
            schemas={ruleSchemas}
            requestedType={ruleType}
            showAlerts={canOpen(session, "alerts")}
            editable={session.permissions.includes("RULE_WRITE")}
          />
        );
        break;
      case "alerts":
        page = (
          <Alerts
            key={routeSearch}
            search={routeSearch}
            editable={session.permissions.includes("ALERT_WRITE")}
          />
        );
        break;
      case "users":
        page = session.editable ? (
          <Users username={session.name} />
        ) : (
          <Alert message={t("没有执行权限")} type="warning" />
        );
        break;
      case "profile":
        page = <Profile changePassword={() => setChangingPassword(true)} />;
        break;
      case "support":
        page = <Support routes={routes} />;
        break;
      case "engine":
        page = <EngineStatus />;
        break;
      case "audit":
        page = <Audit />;
        break;
      case "sources":
        page = <Sources editable={session.editable} />;
        break;
      case "category":
        page = (
          <SymbolCategories
            editable={session.permissions.includes("SETTING_WRITE")}
          />
        );
        break;
      case "group-profiles":
        page = (
          <Settings
            key={route}
            kind={route}
            editable={session.permissions.includes("SETTING_WRITE")}
          />
        );
        break;
      default:
        page =
          mode === "live" && route === "hub-account" ? (
            <LiveAccount key={locationRoute} search={routeSearch} />
          ) : mode === "live" && route === "hub-abadmin" ? (
            <>
              <TradingPageTitle route={route} />
              <div className="panel">
                <LedgerTabs
                  items={[
                    {
                      key: "rules",
                      label: t("路由规则"),
                      children: (
                        <Routing
                          editable={session.permissions.includes(
                            "ROUTING_WRITE",
                          )}
                        />
                      ),
                    },
                    {
                      key: "allocation",
                      label: t("实际分仓"),
                      children: <LiveReport dataset="vts-allocation" />,
                    },
                    {
                      key: "close-allocations",
                      label: t("平仓分配"),
                      children: <LiveReport dataset="vts-close-allocations" />,
                    },
                    {
                      key: "reconciliation",
                      label: t("对冲对账"),
                      children: <LiveReport dataset="vts-reconciliation" />,
                    },
                    {
                      key: "hedges",
                      label: t("LP 对冲成交"),
                      children: <LiveReport dataset="vts-hedges" />,
                    },
                  ]}
                />
              </div>
            </>
          ) : mode === "live" && route === "hub-eodpos" ? (
            <LiveEndOfDay />
          ) : mode === "live" && liveReports[route] ? (
            <LiveReport key={route} dataset={route} />
          ) : mode === "demo" && route === "hub-abadmin" ? (
            <DealerRouting editable={session.permissions.includes("ROUTING_WRITE")} />
          ) : mode === "demo" && route === "hub-nop" && !routeSearch ? (
            <NopOverview readProfiles={session.permissions.includes("SETTING_READ")} writeProfiles={session.permissions.includes("SETTING_WRITE")} />
          ) : mode === "demo" && route === "hub-symrisk" && !routeSearch ? (
            <DealerSymbolRisk readProfiles={session.permissions.includes("SETTING_READ")} writeProfiles={session.permissions.includes("SETTING_WRITE")} />
          ) : mode === "demo" && ["hub-sympnl","hub-recent","hub-country"].includes(route) && !routeSearch ? (
            <DealerPeriodReport key={route} kind={route === "hub-country" ? "country" : route === "hub-recent" ? "recent" : "symbol"} readProfiles={session.permissions.includes("SETTING_READ")} writeProfiles={session.permissions.includes("SETTING_WRITE")} />
          ) : mode === "demo" && route === "hub-clients" && !routeSearch ? (
            <ClientOverview readProfiles={session.permissions.includes("SETTING_READ")} writeProfiles={session.permissions.includes("SETTING_WRITE")} />
          ) : mode === "demo" && titles[route] ? (
            <Reports
              search={routeSearch}
              key={locationRoute}
              dataset={route}
              editRouting={session.permissions.includes("ROUTING_WRITE")}
              editLimit={session.permissions.includes("LIMIT_WRITE")}
              editLp={session.permissions.includes("LP_WRITE")}
            />
          ) : (
            <Alert type="warning" message={t("页面不存在")} />
          );
    }
  return (
    <div className={"shell" + (collapsed ? " nav-collapsed" : "")}>
      <aside>{menu}</aside>
      <button
        className="sidebar-toggle"
        aria-expanded={!collapsed}
        aria-label={t(collapsed ? "展开侧栏" : "折叠侧栏")}
        onClick={() => {
          localStorage.setItem("lex:nav-collapsed", String(!collapsed));
          setCollapsed(!collapsed);
        }}
      >
        {collapsed ? "›" : "‹"}
      </button>
      {changingPassword && (
        <ChangePassword
          close={() => setChangingPassword(false)}
          done={logout}
        />
      )}
      <Drawer
        placement="left"
        rootClassName="mobile-drawer"
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        width={248}
      >
        {menu}
      </Drawer>
      <div className="body">
        <header>
          <Button
            className="mobile-menu"
            aria-label={t("菜单")}
            icon={<MenuOutlined />}
            onClick={() => setMenuOpen(true)}
          />
          {tabs}
          <div className="header-actions">
            {session.permissions.includes("ALERT_READ") && (
              <AlertNotifications />
            )}
            <span className="theme-switch">
              <span aria-hidden="true">
                {themeChoice.value === "dark"
                  ? "☽"
                  : themeChoice.value === "light"
                    ? "☀️"
                    : "◐"}
              </span>
              <select
                value={themeChoice.value}
                aria-label={t("界面主题")}
                title={t("界面主题")}
                onChange={(e) =>
                  themeChoice.set(e.currentTarget.value as ThemePreference)
                }
              >
                <option value="dark">{t("深色")}</option>
                <option value="light">{t("浅色")}</option>
                <option value="system">{t("跟随系统")}</option>
              </select>
            </span>
            <LanguageSelect />
            <Dropdown
              trigger={["click"]}
              placement="bottomRight"
              menu={{
                items: [
                  {
                    key: "profile",
                    label: t("个人资料"),
                    icon: <UserOutlined aria-hidden="true" />,
                  },
                  {
                    key: "logout",
                    label: t("退出"),
                    icon: <LogoutOutlined aria-hidden="true" />,
                    danger: true,
                  },
                ],
                onClick: async ({ key }) => {
                  if (key === "profile") {
                    location.hash = "/profile";
                    return;
                  }
                  try {
                    await write("/session/logout", "POST");
                    logout();
                  } catch (e) {
                    message.error(messageOf(e));
                  }
                },
              }}
            >
              <Button type="text" aria-haspopup="menu" title={session.name}>
                <span className="account-name">{session.name}</span>
                <DownOutlined aria-hidden="true" />
              </Button>
            </Dropdown>
          </div>
        </header>
        <main data-route={route}>
          <TradingReportContext.Provider value={areaFor(route) === "hub"}>
            {page}
          </TradingReportContext.Provider>
        </main>
      </div>
    </div>
  );
}

function Workspace() {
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
  if (error)
    return (
      <Alert
        type="error"
        message={error}
        action={<Button onClick={() => location.reload()}>{t("重试")}</Button>}
      />
    );
  if (session === undefined) return <Spin fullscreen />;
  return session ? (
    <Shell session={session} logout={() => setSession(null)} />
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
  return (
    <ConfigProvider
      locale={{ zh: zhCN, en: enUS }[language]}
      theme={{
        algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          colorPrimary: dark ? "#4f8cff" : "#1677ff",
          colorBgContainer: dark ? "#131c2b" : "#ffffff",
          borderRadius: 8,
          fontFamily:
            '"Segoe UI", -apple-system, system-ui, Roboto, sans-serif',
        },
      }}
    >
      <AntApp notification={{ stack: false }}>
        <ThemeChoice.Provider value={{ value: choice, set: setChoice }}>
          <Workspace />
        </ThemeChoice.Provider>
      </AntApp>
    </ConfigProvider>
  );
}
