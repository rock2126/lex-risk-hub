import {
  StockOutlined,
  SafetyCertificateOutlined,
  AppstoreOutlined,
  QuestionCircleOutlined,
  SettingOutlined,
} from "@ant-design/icons";
import { t } from "../i18n/locale";

const areas = [
  { key: "hub", label: t("交易运营"), icon: StockOutlined },
  { key: "rg", label: t("风险监控"), icon: SafetyCertificateOutlined },
  { key: "admin", label: t("平台管理"), icon: AppstoreOutlined },
] as const;
type Area = (typeof areas)[number]["key"] | "support";
const administration = new Set([
  "sources",
  "profile",
  "audit",
  "users",
  "roles",
  "settings",
]);
export function areaFor(route: string): Area {
  if (route === "support") return "support";
  if (
    route.startsWith("hub-") ||
    route.startsWith("mt5-") ||
    route === "liquidity" ||
    route === "accounts" ||
    route === "products" ||
    route === "category"
  )
    return "hub";
  return administration.has(route) ? "admin" : "rg";
}

export function WorkspaceNavigation({
  route,
  routes,
}: {
  route: string;
  routes: string[];
}) {
  return (
    <nav className="workspace-tabs" aria-label={t("工作区")}>
      {areas.map(({ key, label, icon: Icon }) => {
        const first = routes.find(
          (routeKey) => routeKey !== "settings" && areaFor(routeKey) === key,
        );
        if (!first) return null;
        return (
          <a
            key={key}
            href={"#/" + first}
            aria-current={
              route !== "support" &&
              route !== "settings" &&
              areaFor(route) === key
                ? "page"
                : undefined
            }
          >
            <Icon aria-hidden="true" />
            {label}
          </a>
        );
      })}
      {routes.includes("settings") && (
        <a
          href="#/settings"
          aria-current={route === "settings" ? "page" : undefined}
        >
          <SettingOutlined aria-hidden="true" />
          {t("全局设置")}
        </a>
      )}
      <a
        href="#/support"
        aria-current={route === "support" ? "page" : undefined}
      >
        <QuestionCircleOutlined aria-hidden="true" />
        {t("帮助")}
      </a>
    </nav>
  );
}
