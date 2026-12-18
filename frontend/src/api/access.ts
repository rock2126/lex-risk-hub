import type { Session } from "../pages/Login";
const permissions: Record<string, string> = {
  dashboard: "DASHBOARD_READ",
  rules: "RULE_READ",
  alerts: "ALERT_READ",
  audit: "AUDIT_READ",
  sources: "SOURCE_READ",
  "group-profiles": "SETTING_READ",
  category: "SETTING_READ",
  users: "USER_READ",
  roles: "ROLE_READ",
  settings: "POLICY_READ",
};
export function canOpen(session: Session, route: string) {
  if (route === "profile" || route === "support") return true;
  if (session.editable) return true;
  if (session.menus && !session.menus.includes(route)) return false;
  return session.permissions.includes(permissions[route] ?? "REPORT_READ");
}

export function canDelegate(
  session: Session,
  access: { grants: string[]; menus: string[] },
) {
  return session.editable || (
    access.grants.every((grant) => session.permissions.includes(grant)) &&
    access.menus.every((menu) => session.menus?.includes(menu))
  );
}
