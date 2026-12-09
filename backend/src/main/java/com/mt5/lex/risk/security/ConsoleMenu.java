package com.mt5.lex.risk.security;

import java.util.*;
import java.util.stream.Collectors;

public enum ConsoleMenu {
  HUB_RISK("hub-risk", "实时风险监控", "风险总览", "REPORT_READ", List.of()),
  HUB_CURRENCY("hub-currency", "实时风险监控", "货币敞口", "REPORT_READ", List.of()),
  HUB_SYMRISK("hub-symrisk", "实时风险监控", "品种风险", "REPORT_READ", List.of("LIMIT_WRITE")),
  HUB_NOP("hub-nop", "实时风险监控", "NOP 监控", "REPORT_READ", List.of()),
  HUB_DAILY("hub-daily", "分析", "日度趋势", "REPORT_READ", List.of()),
  HUB_COUNTRY("hub-country", "分析", "国家分析", "REPORT_READ", List.of()),
  HUB_CLIENTS("hub-clients", "分析", "客户总览", "REPORT_READ", List.of()),
  HUB_ACCOUNT("hub-account", "分析", "客户查询", "REPORT_READ", List.of()),
  HUB_OPEN("hub-open", "报表", "持仓报告", "REPORT_READ", List.of()),
  HUB_REPORT("hub-report", "报表", "平仓报告", "REPORT_READ", List.of()),
  HUB_EODPOS("hub-eodpos", "报表", "EOD 日切持仓", "REPORT_READ", List.of()),
  HUB_SYMPNL("hub-sympnl", "报表", "品种盈亏", "REPORT_READ", List.of()),
  HUB_RECENT("hub-recent", "报表", "近期盈亏", "REPORT_READ", List.of()),
  HUB_BALANCE("hub-balance", "报表", "余额变化", "REPORT_READ", List.of()),
  HUB_ABADMIN("hub-abadmin", "HUB 管理", "A/B 路由管理", "REPORT_READ", List.of("ROUTING_WRITE")),
  LIQUIDITY("liquidity", "HUB 管理", "流动性提供商", "REPORT_READ", List.of("LP_WRITE")),
  MT5_ORDERS("mt5-orders", "报表", "当前挂单", "REPORT_READ", List.of()),
  MT5_DEALS("mt5-deals", "报表", "成交明细", "REPORT_READ", List.of()),
  DASHBOARD("dashboard", "风控中心", "仪表板", "DASHBOARD_READ", List.of()),
  RULES("rules", "风控中心", "规则管理", "RULE_READ", List.of("RULE_WRITE")),
  ALERTS("alerts", "风控中心", "告警处理", "ALERT_READ", List.of("ALERT_WRITE")),
  ACCOUNTS("accounts", "风控中心", "交易账户", "REPORT_READ", List.of()),
  PRODUCTS("products", "风控中心", "产品目录", "REPORT_READ", List.of()),
  CATEGORY("category", "风控中心", "品种分类", "SETTING_READ", List.of("SETTING_WRITE")),
  GROUP_PROFILES("group-profiles", "风控中心", "账户组筛选方案", "SETTING_READ", List.of("SETTING_WRITE")),
  SOURCES("sources", "管理", "实时数据源", "SOURCE_READ", List.of("SOURCE_WRITE")),
  USERS("users", "管理", "用户管理", "USER_READ", List.of("USER_WRITE")),
  ROLES("roles", "管理", "角色权限", "ROLE_READ", List.of("ROLE_WRITE")),
  AUDIT("audit", "管理", "操作审计", "AUDIT_READ", List.of()),
  SETTINGS("settings", "管理", "全局设置", "POLICY_READ", List.of("POLICY_WRITE"));

  private final String key;
  private final String group;
  private final String label;
  private final String readPermission;
  private final List<String> writePermissions;

  ConsoleMenu(
      String key,
      String group,
      String label,
      String readPermission,
      List<String> writePermissions) {
    this.key = key;
    this.group = group;
    this.label = label;
    this.readPermission = readPermission;
    this.writePermissions = writePermissions;
  }

  public record Option(
      String key,
      String group,
      String label,
      String readPermission,
      List<String> writePermissions) {}

  public String key() {
    return key;
  }

  public String readPermission() {
    return readPermission;
  }

  public List<String> writePermissions() {
    return writePermissions;
  }

  public static List<Option> options() {
    return Arrays.stream(values())
        .map(m -> new Option(m.key, m.group, m.label, m.readPermission, m.writePermissions))
        .toList();
  }

  public static Set<String> allKeys() {
    return Arrays.stream(values()).map(ConsoleMenu::key).collect(Collectors.toCollection(LinkedHashSet::new));
  }

  public static boolean validKeys(Collection<String> keys) {
    return keys != null && allKeys().containsAll(keys);
  }

  public static List<String> defaultMenusForGrants(String role, Collection<String> grants) {
    if ("ADMIN".equals(role)) return List.copyOf(allKeys());
    Set<String> grantSet = grants == null ? Set.of() : Set.copyOf(grants);
    return Arrays.stream(values())
        .filter(m -> grantSet.contains(m.readPermission))
        .map(ConsoleMenu::key)
        .toList();
  }

  public static List<String> resolveMenus(
      String role, Collection<String> storedMenus, Collection<String> grants) {
    if ("ADMIN".equals(role)) return List.copyOf(allKeys());
    if (storedMenus == null || storedMenus.isEmpty()) {
      return defaultMenusForGrants(role, grants);
    }
    Set<String> known = allKeys();
    return storedMenus.stream().filter(known::contains).distinct().sorted().toList();
  }

  public static Set<String> requiredReadPermissions(Collection<String> menus) {
    if (menus == null || menus.isEmpty()) return Set.of();
    Map<String, String> byKey =
        Arrays.stream(values()).collect(Collectors.toMap(ConsoleMenu::key, ConsoleMenu::readPermission));
    return menus.stream()
        .map(byKey::get)
        .filter(Objects::nonNull)
        .collect(Collectors.toSet());
  }
}
