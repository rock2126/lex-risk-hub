import {
  StockOutlined,
  SafetyCertificateOutlined,
  AppstoreOutlined,
  SettingOutlined,
} from "@ant-design/icons";
import { t } from "../i18n/locale";

const areas = [
  { key: "hub", label: t("交易运营"), icon: StockOutlined },
  { key: "rg", label: t("风险监控"), icon: SafetyCertificateOutlined },
  { key: "admin", label: t("平台管理"), icon: AppstoreOutlined },
  { key: "settings", label: t("设置"), icon: SettingOutlined },
] as const;
type Area = (typeof areas)[number]["key"];
const administration = new Set(["sources", "profile", "audit", "users", "roles"]);
export function areaFor(route: string): Area {
  if (route === "support" || route === "settings") return "settings";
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
        const first = routes.find((routeKey) => areaFor(routeKey) === key);
        if (!first) return null;
        return (
          <a
            key={key}
            href={"#/" + first}
            aria-current={areaFor(route) === key ? "page" : undefined}
          >
            <Icon aria-hidden="true" />
            {label}
          </a>
        );
      })}
    </nav>
  );
}
