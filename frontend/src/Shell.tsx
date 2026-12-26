import { PolicyContext, useSessionPolicy } from "./api/policy";
import type { Rule, RuleSchema } from "./api/types";
import { TradingReportContext } from "./components/TradingReportContext";
import { ApiRequestStatus, BubbleRing } from "./components/ApiRequestStatus";
import { handleCsvLink } from "./components/handleCsvLink";
import Brand from "./components/Brand";
import RuleFamilyNavigation from "./components/RuleFamilyNavigation";

import { t } from "./i18n/locale";
import { canOpen } from "./api/access";
import type { Session } from "./pages/Login";
import enUS from "antd/locale/en_US";
import zhCN from "antd/locale/zh_CN";

import { changeMode, dataMode, type DataMode } from "./api/mode";
import { NavigationIcon } from "./components/NavigationIcon";
import { liveReports } from "./pages/liveReports";
import {
  Alert,
  App as AntApp,
  ConfigProvider,
  theme,
  Button,
  Drawer,
  Dropdown,
  Menu,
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
import { lazy, useEffect, useState } from "react";
import PageBoundary from "./components/PageBoundary";
import "./pages/dashboard.css";
import type { ThemePreference } from "./App";
import {
  messageOf,
  useResource,
  write,
} from "./api/client";
import { groups, titles } from "./catalog";
import AlertNotifications from "./components/AlertNotifications";

const Users = lazy(() => import("./pages/Users"));
const ChangePassword = lazy(() => import("./pages/Users").then((m) => ({ default: m.ChangePassword })));
const LiveReport = lazy(() => import("./pages/LiveReport"));
const LiveLedgerWorkspace = lazy(() => import("./pages/analytics/LiveLedgerWorkspace"));
const BalanceReport = lazy(() => import("./pages/analytics/BalanceReport"));
const DealerRouting = lazy(() => import("./pages/analytics/DealerRouting"));
const DealerPeriodReport = lazy(() => import("./pages/analytics/DealerPeriodReport"));
const DealerSymbolRisk = lazy(() => import("./pages/analytics/DealerSymbolRisk"));
const NopOverview = lazy(() => import("./pages/analytics/NopOverview"));
const ClientOverview = lazy(() => import("./pages/analytics/ClientOverview"));
const Liquidity = lazy(() => import("./pages/Liquidity"));
const Roles = lazy(() => import("./pages/Roles"));
const LiveAccount = lazy(() => import("./pages/LiveAccount"));
const Profile = lazy(() => import("./pages/Profile"));
const Support = lazy(() => import("./pages/Support"));
const TradingAccounts = lazy(() => import("./pages/TradingAccounts"));
const ProductDirectory = lazy(() => import("./pages/ProductDirectory"));
const Reports = lazy(() => import("./pages/Reports"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Rules = lazy(() => import("./pages/Rules"));
const Alerts = lazy(() => import("./pages/Alerts"));
const Settings = lazy(() => import("./pages/Settings"));
const SymbolCategories = lazy(() => import("./pages/SymbolCategories"));
const Sources = lazy(() => import("./pages/Sources"));
const Audit = lazy(() => import("./pages/Audit"));
const PolicySettings = lazy(() => import("./pages/admin/PolicySettings"));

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
  "group-profiles",
  "users",
  "roles",
  "settings",
  "support",
]);
interface ShellProps {
  session: Session;
  logout: () => void;
  themeChoice: { value: ThemePreference; set: (value: ThemePreference) => void };
}

export default function Shell({ dark, ...props }: ShellProps & { dark: boolean }) {
  const policy = useSessionPolicy();
  return (
    <ConfigProvider
      locale={{ zh: zhCN, en: enUS }[language]}
      spin={{ indicator: <BubbleRing /> }}
      theme={{
        algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          colorPrimary: dark ? "#4f8cff" : "#1677ff",
          colorBgContainer: dark ? "#131c2b" : "#ffffff",
          colorBgElevated: dark ? "#131c2b" : "#ffffff",
          borderRadius: 8,
          fontFamily:
            '"Segoe UI", -apple-system, system-ui, Roboto, sans-serif',
        },
      }}
    >
      <AntApp notification={{ stack: false, maxCount: 3 }}>
        <PolicyContext.Provider value={policy}>
          <Console {...props} />
        </PolicyContext.Provider>
      </AntApp>
    </ConfigProvider>
  );
}

function Console({ session, logout, themeChoice }: ShellProps) {
  const readRoute = () => {
    const route =
      location.hash.slice(2) ||
      (canOpen(session, "hub-risk")
        ? "hub-risk"
        : canOpen(session, "dashboard")
          ? "dashboard"
          : groups.flatMap((group) => group.items)
              .find(([key]) => canOpen(session, key) && key !== "support" &&
                (dataMode() === "live" || !["mt5-orders", "mt5-deals"].includes(key)))?.[0]
              ?? "profile");
    const aliases: Record<string, string> = {
      me: "profile",
      symcat: "category",
      account: "accounts",
      operlog: "audit",
      datasource: "sources",
      engine: "sources",
      company: "settings",
      email: "settings",
    };
    const [path, search] = route.split("?");
    return (Object.hasOwn(aliases, path) ? aliases[path] : path) + (search === undefined ? "" : "?" + search);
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
              : Object.hasOwn(liveReports, key) || sharedLiveRoutes.has(key)),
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
  const schemaResource = useResource<RuleSchema[]>(
    showRuleNavigation ||
      ((route === "dashboard" || route === "alerts") && canOpen(session, route))
      ? "/rules/schemas"
      : null,
  );
  // Keep cross-broker comparison next to quote interruption (type 6) in both rule menus.
  const menuOrder = (schema: RuleSchema) =>
    schema.slug === "quote-comparison" ? 6.5 : schema.type;
  const ruleSchemas = {
    ...schemaResource,
    data: schemaResource.data?.slice().sort((a, b) => menuOrder(a) - menuOrder(b)),
  };
  const rules = useResource<Rule[]>(showRuleNavigation ? "/rules" : null);
  const tabs = <WorkspaceNavigation route={route} routes={routes} />;
  const activeGroups = navigation
    .map((g) => ({
      ...g,
      items: g.items.filter(([key]) => areaFor(key) === areaFor(route)),
    }))
    .filter((g) => g.items.length);
  // Settings and Help share one workspace, so show them under a single heading.
  if (areaFor(route) === "settings" && activeGroups.length > 1) {
    activeGroups.splice(0, activeGroups.length, {
      title: t("设置"),
      items: activeGroups.flatMap((g) => g.items),
    });
  }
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
            readProfiles={canOpen(session, "group-profiles")}
            writeProfiles={session.permissions.includes("SETTING_WRITE")}
          />
        );
        break;
      case "liquidity":
        page = (
          <Liquidity editable={session.permissions.includes("LP_WRITE")} />
        );
        break;
      case "settings":
        page = (
          <PolicySettings
            editable={session.permissions.includes("POLICY_WRITE")}
            mailEditable={session.role === "ADMIN"}
          />
        );
        break;
      case "roles":
        page = <Roles session={session} />;
        break;
      case "dashboard":
        page = <Dashboard schemas={schemaResource.data} openAlerts={canOpen(session, "alerts")} />;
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
            orderedSchemas={ruleSchemas.data}
            key={routeSearch}
            search={routeSearch}
            editable={session.permissions.includes("ALERT_WRITE")}
          />
        );
        break;
      case "users":
        page = <Users session={session} />;
        break;
      case "profile":
        page = <Profile changePassword={() => setChangingPassword(true)} />;
        break;
      case "support":
        page = <Support routes={routes} />;
        break;
      case "audit":
        page = <Audit />;
        break;
      case "sources":
        page = (
          <Sources editable={session.permissions.includes("SOURCE_WRITE")} admin={session.editable} />
        );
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
          ) : route === "hub-abadmin" ? (
            <DealerRouting
              editable={session.permissions.includes("ROUTING_WRITE")}
            />
          ) : route === "hub-nop" && (mode === "live" || !routeSearch) ? (
            <NopOverview
              readProfiles={canOpen(session, "group-profiles")}
              writeProfiles={session.permissions.includes("SETTING_WRITE")}
            />
          ) : route === "hub-symrisk" && (mode === "live" || !routeSearch) ? (
            <DealerSymbolRisk
              editLimits={session.permissions.includes("LIMIT_WRITE")}
              readProfiles={canOpen(session, "group-profiles")}
              writeProfiles={session.permissions.includes("SETTING_WRITE")}
            />
          ) : ["hub-sympnl", "hub-recent", "hub-country"].includes(route) &&
            (mode === "live" || !routeSearch) ? (
            <DealerPeriodReport
              key={route}
              kind={
                route === "hub-country"
                  ? "country"
                  : route === "hub-recent"
                    ? "recent"
                    : "symbol"
              }
              readProfiles={canOpen(session, "group-profiles")}
              writeProfiles={session.permissions.includes("SETTING_WRITE")}
            />
          ) : route === "hub-clients" && (mode === "live" || !routeSearch) ? (
            <ClientOverview
              readProfiles={canOpen(session, "group-profiles")}
              writeProfiles={session.permissions.includes("SETTING_WRITE")}
            />
          ) : mode === "live" &&
            [
              "hub-risk",
              "hub-currency",
              "hub-daily",
              "hub-open",
              "hub-report",
              "hub-eodpos",
            ].includes(route) ? (
            <LiveLedgerWorkspace
              key={locationRoute}
              route={route}
              search={routeSearch}
              alerts={canOpen(session, "alerts")}
              readProfiles={canOpen(session, "group-profiles")}
              writeProfiles={session.permissions.includes("SETTING_WRITE")}
            />
          ) : mode === "live" && Object.hasOwn(liveReports, route) ? (
            <LiveReport key={route} dataset={route} />
          ) : mode === "demo" && Object.hasOwn(titles, route) && !["mt5-orders", "mt5-deals"].includes(route) ? (
            <Reports
              search={routeSearch}
              key={locationRoute}
              dataset={route}
              editRouting={session.permissions.includes("ROUTING_WRITE")}
            />
          ) : (
            <Alert type="warning" message={t("页面不存在")} />
          );
    }
  return (
    <div
      data-workspace={areaFor(route)}
      className={"shell" + (collapsed ? " nav-collapsed" : "")}
    >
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
        <PageBoundary>
          <ChangePassword close={() => setChangingPassword(false)} done={logout} />
        </PageBoundary>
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
                  if (key !== "logout") {
                    location.hash = "/" + key;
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
          <ApiRequestStatus />
        </header>
        <main
          data-route={route}
          onClick={(event) =>
            handleCsvLink(event, (error) => message.error(messageOf(error)))
          }
        >
          <TradingReportContext.Provider
            key={areaFor(route) === "hub" ? route : "workspace"}
            value={areaFor(route) === "hub"}
          >
            <PageBoundary key={route}>{page}</PageBoundary>
          </TradingReportContext.Provider>
        </main>
      </div>
    </div>
  );
}
