package com.mt5.lex.risk;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public record AuditLog(JdbcTemplate jdbc, DataMode mode) {
  public record Description(String menu, String feature) {}

  public void record(String actor, String action, long id) {
    record(actor, action, String.valueOf(id), "");
  }

  public void record(String actor, String action, String id) {
    record(actor, action, id, "");
  }

  public void record(String actor, String action, long id, String detail) {
    record(actor, action, String.valueOf(id), detail);
  }

  public void record(String actor, String action, String id, String detail) {
    var desc = describe(action);
    jdbc.update(
        "INSERT INTO risk_audit(actor,action,entity_id,menu,feature,detail,data_mode)"
            + " VALUES(?,?,?,?,?,?,?)",
        actor,
        action,
        id,
        desc.menu(),
        desc.feature(),
        trimDetail(detail),
        mode.name());
  }

  public static String trimDetail(String detail) {
    if (detail == null) return "";
    String clean = detail.strip();
    return clean.length() > 1000 ? clean.substring(0, 1000) : clean;
  }

  public static Description describe(String action) {
    if (action == null || action.isBlank()) return new Description("系统", "未知操作");
    if (action.startsWith("rule.")) {
      return switch (action) {
        case "rule.create" -> new Description("规则管理", "新建风控规则");
        case "rule.update" -> new Description("规则管理", "编辑风控规则");
        case "rule.delete" -> new Description("规则管理", "删除风控规则");
        case "rule.enable" -> new Description("规则管理", "自动启用规则");
        case "rule.from_template" -> new Description("规则管理", "初始化模板规则");
        case "rule.from_demo" -> new Description("规则管理", "同步内置规则");
        default -> new Description("规则管理", "规则变更（" + action + "）");
      };
    }
    if (action.startsWith("source.")) {
      return switch (action) {
        case "source.register" -> new Description("实时数据源", "注册事件数据源");
        case "source.manager.register" -> new Description("实时数据源", "接入 Manager API 数据源");
        case "source.update" -> new Description("实时数据源", "修改数据源配置");
        default -> new Description("实时数据源", "数据源变更（" + action + "）");
      };
    }
    if (action.equals("quote-history.import")) {
      return new Description("实时数据源", "导入历史行情");
    }
    if (action.startsWith("alert.")) {
      return switch (action) {
        case "alert.bulk-viewed" -> new Description("告警处理", "批量标记告警已查看");
        case "alert.viewed" -> new Description("告警处理", "标记告警已查看");
        case "alert.handled" -> new Description("告警处理", "标记告警已处理");
        case "alert.ignored" -> new Description("告警处理", "忽略告警");
        case "alert.pending" -> new Description("告警处理", "重置告警为待处理");
        default -> new Description("告警处理", "处置告警（" + action.substring(6) + "）");
      };
    }
    if (action.startsWith("user.")) {
      return switch (action) {
        case "user.create" -> new Description("用户管理", "创建用户");
        case "user.access" -> new Description("用户管理", "修改用户角色与权限");
        case "user.reset-password" -> new Description("用户管理", "重置用户密码");
        case "user.change-password" -> new Description("个人资料", "修改登录密码");
        case "user.profile" -> new Description("个人资料", "更新个人资料与提醒偏好");
        case "user.company-access" -> new Description("用户管理", "修改数据范围权限");
        default -> new Description("用户管理", "用户变更（" + action + "）");
      };
    }
    if (action.startsWith("role.")) {
      return switch (action) {
        case "role.create" -> new Description("角色权限", "新建角色");
        case "role.update" -> new Description("角色权限", "编辑角色权限");
        case "role.delete" -> new Description("角色权限", "删除角色");
        default -> new Description("角色权限", "角色变更（" + action + "）");
      };
    }
    if (action.startsWith("routing.")) {
      return switch (action) {
        case "routing.create" -> new Description("A/B 路由管理", "新建路由规则");
        case "routing.update" -> new Description("A/B 路由管理", "编辑路由规则");
        case "routing.delete" -> new Description("A/B 路由管理", "删除路由规则");
        default -> new Description("A/B 路由管理", "路由规则变更");
      };
    }
    if (action.startsWith("attribution.")) {
      String label = action.contains(".events.") ? "带仓转事件" : "STP 记录";
      if (action.endsWith(".create")) return new Description("A/B 路由管理", "新建" + label);
      if (action.endsWith(".delete")) return new Description("A/B 路由管理", "删除" + label);
      return new Description("A/B 路由管理", "编辑" + label);
    }
    if (action.startsWith("lp.")) {
      return switch (action) {
        case "lp.create" -> new Description("流动性提供商", "新增 LP 账户");
        case "lp.update" -> new Description("流动性提供商", "编辑 LP 账户");
        case "lp.remove" -> new Description("流动性提供商", "删除 LP 账户");
        default -> new Description("流动性提供商", "LP 账户变更");
      };
    }
    if (action.startsWith("limit.update.")) {
      return new Description("品种风险", "更新品种风险限额（" + action.substring("limit.update.".length()) + "）");
    }
    if (action.startsWith("category.")) {
      return switch (action) {
        case "category.create" -> new Description("品种分类", "新增品种分类映射");
        case "category.update" -> new Description("品种分类", "编辑品种分类映射");
        case "category.delete" -> new Description("品种分类", "删除品种分类映射");
        default -> new Description("品种分类", "品种分类变更");
      };
    }
    if (action.startsWith("group-profiles.")) {
      return switch (action) {
        case "group-profiles.create" -> new Description("账户组筛选方案", "新增账户组筛选方案");
        case "group-profiles.update" -> new Description("账户组筛选方案", "编辑账户组筛选方案");
        case "group-profiles.delete" -> new Description("账户组筛选方案", "删除账户组筛选方案");
        default -> new Description("账户组筛选方案", "账户组筛选方案变更");
      };
    }
    if (action.equals("policy.update")) {
      return new Description("全局设置", "更新系统运行与通知策略");
    }
    if (action.startsWith("channel.update.")) {
      return new Description("全局设置", "更新通知渠道（" + action.substring("channel.update.".length()) + "）");
    }
    if (action.startsWith("smtp.")) {
      return new Description("全局设置", "邮件服务配置（" + action + "）");
    }
    if (action.startsWith("company.")) {
      return new Description("用户管理", "公司配置变更（" + action + "）");
    }
    return new Description("系统", action);
  }
}
