package com.mt5.lex.risk.security;

import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

public enum ConsolePermission {
  DASHBOARD_READ("监控中心"),
  REPORT_READ("交易和风险报表"),
  ROUTING_WRITE("编辑分仓规则"),
  LIMIT_WRITE("编辑品种风险限额"),
  LP_WRITE("管理 LP 资金"),
  ALERT_READ("查看告警"),
  ALERT_WRITE("处置告警"),
  RULE_READ("查看规则"),
  RULE_WRITE("修改规则"),
  SOURCE_READ("查看数据源和采集快照"),
  SETTING_READ("查看分类和筛选方案"),
  SETTING_WRITE("修改分类和筛选方案"),
  AUDIT_READ("操作审计");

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
    if (role.equals("VIEWER"))
      return Arrays.stream(values()).map(Enum::name).filter(k -> k.endsWith("_READ")).toList();
    return stored;
  }

  static boolean valid(Set<String> grants) {
    var known = Arrays.stream(values()).map(Enum::name).collect(Collectors.toSet());
    return known.containsAll(grants)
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
