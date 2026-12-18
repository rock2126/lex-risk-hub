package com.mt5.lex.risk.security;

import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

public enum ConsolePermission {
  DASHBOARD_READ("仪表板 · 查看"),
  REPORT_READ("交易与风险报表 · 查看"),
  ROUTING_WRITE("A/B 路由管理 · 编辑/写入"),
  LIMIT_WRITE("品种风险限额 · 编辑/写入"),
  LP_WRITE("流动性提供商 · 编辑/写入"),
  ALERT_READ("告警处理 · 查看"),
  ALERT_WRITE("告警处理 · 处置/编辑"),
  RULE_READ("规则管理 · 查看"),
  RULE_WRITE("规则管理 · 新建/编辑/删除"),
  SOURCE_READ("实时数据源 · 查看"),
  SOURCE_WRITE("实时数据源 · 编辑/写入"),
  SETTING_READ("品种分类与筛选方案 · 查看"),
  SETTING_WRITE("品种分类与筛选方案 · 编辑/写入"),
  AUDIT_READ("操作审计 · 查看"),
  USER_READ("用户管理 · 查看"),
  USER_WRITE("用户管理 · 创建/编辑"),
  ROLE_READ("角色权限 · 查看"),
  ROLE_WRITE("角色权限 · 创建/编辑/删除"),
  POLICY_READ("功能开关 · 查看"),
  POLICY_WRITE("功能开关 · 编辑/保存");

  private final String label;

  ConsolePermission(String label) {
    this.label = label;
  }

  public record Option(String key, String label) {}

  static List<Option> options() {
    return Arrays.stream(values()).map(p -> new Option(p.name(), p.label)).toList();
  }

  static List<String> grants(String role, List<String> stored) {
    if (role.equals("ADMIN")) return Arrays.stream(values()).map(Enum::name).toList();
    if (role.equals("COMPANY_READER"))
      return stored.stream().filter(Set.of("ALERT_READ", "RULE_READ")::contains).toList();
    if (role.equals("VIEWER"))
      return Arrays.stream(values())
          .map(Enum::name)
          .filter(
              k ->
                  k.endsWith("_READ")
                      && !k.equals("USER_READ")
                      && !k.equals("ROLE_READ")
                      && !k.equals("POLICY_READ"))
          .toList();
    return stored.stream().filter(ConsolePermission::isKnown).toList();
  }

  private static final Set<String> KNOWN =
      Arrays.stream(values()).map(Enum::name).collect(Collectors.toUnmodifiableSet());

  static boolean isKnown(String key) {
    return key != null && KNOWN.contains(key);
  }

  static boolean valid(Set<String> grants) {
    return KNOWN.containsAll(grants)
        && grants.stream()
            .filter(g -> g.endsWith("_WRITE"))
            .allMatch(
                g ->
                    grants.contains(
                        (g.equals("LP_WRITE")
                                || g.equals("LIMIT_WRITE")
                                || g.equals("ROUTING_WRITE"))
                            ? "REPORT_READ"
                            : g.replace("_WRITE", "_READ")));
  }
}
