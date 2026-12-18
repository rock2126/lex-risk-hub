package com.mt5.lex.risk.security;

import static org.junit.jupiter.api.Assertions.*;

import com.mt5.lex.risk.AuditLog;
import java.io.ObjectStreamClass;
import java.lang.reflect.Field;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.Test;

class AccessAndAuditTest {
  @Test
  void legacySessionIdentityRemainsDeserializableAndGetsDefaultMenus() throws Exception {
    assertEquals(1L, ObjectStreamClass.lookup(ConsoleIdentity.class).getSerialVersionUID());
    var identity =
        new ConsoleIdentity(
            1, "reader", "hash", "CUSTOM", true, 0, List.of("REPORT_READ"), List.of());
    Field menus = ConsoleIdentity.class.getDeclaredField("menus");
    menus.setAccessible(true);
    menus.set(identity, null);
    Field currentAuthorization = ConsoleIdentity.class.getDeclaredField("currentAuthorization");
    currentAuthorization.setAccessible(true);
    currentAuthorization.set(identity, false);

    assertFalse(identity.currentAuthorization());
    assertEquals(
        ConsoleMenu.defaultMenusForGrants("CUSTOM", List.of("REPORT_READ")), identity.menus());
  }

  @Test
  void auditDescribeMapsMenuAndFeature() {
    var ruleUpdate = AuditLog.describe("rule.update");
    assertEquals("规则管理", ruleUpdate.menu());
    assertEquals("编辑风控规则", ruleUpdate.feature());

    var userCreate = AuditLog.describe("user.create");
    assertEquals("用户管理", userCreate.menu());
    assertEquals("创建用户", userCreate.feature());

    var limit = AuditLog.describe("limit.update.XAUUSD");
    assertEquals("品种风险", limit.menu());
    assertTrue(limit.feature().contains("XAUUSD"));
  }

  @Test
  void writePermissionsRequireMatchingReadPermission() {
    assertTrue(ConsolePermission.valid(Set.of("USER_READ", "USER_WRITE")));
    assertFalse(ConsolePermission.valid(Set.of("USER_WRITE")));
    assertTrue(ConsolePermission.valid(Set.of("SOURCE_READ", "SOURCE_WRITE")));
    assertFalse(ConsolePermission.valid(Set.of("SOURCE_WRITE")));
    assertTrue(ConsolePermission.valid(Set.of("REPORT_READ", "ROUTING_WRITE")));
    assertFalse(ConsolePermission.valid(Set.of("ROUTING_WRITE")));
  }

  @Test
  void companyScopeAndRoleAuthorityNamesCannotIntroduceWriteAccess() {
    assertEquals(List.of("RULE_READ", "ALERT_READ"), ConsolePermission.grants("COMPANY_READER",
        List.of("RULE_READ", "USER_WRITE", "REPORT_READ", "ALERT_READ", "ALERT_WRITE")));
    for (String key : List.of("READ", "WRITE")) {
      var user = new ConsoleIdentity(2, "legacy", "hash", key, true, 1, List.of(), List.of());
      assertEquals(key, user.role());
      assertTrue(user.getAuthorities().isEmpty());
    }
  }

  @Test
  void delegatedManagementChecksPermissionsAndMenuScope() {
    var actor = new ConsoleIdentity(2, "operator", "hash", "OPS", true, 1,
        List.of("REPORT_READ", "USER_READ", "USER_WRITE"), List.of("users", "hub-risk"));
    assertTrue(actor.mayDelegate(List.of("REPORT_READ"), List.of("hub-risk")));
    assertFalse(actor.mayDelegate(List.of("REPORT_READ"), List.of("hub-account")));
    assertFalse(actor.mayDelegate(List.of("ROLE_WRITE"), List.of("users")));
  }

  @Test
  void normalizeGrantsAddsRequiredReadPermissionsForSelectedMenus() {
    var grants = RoleController.normalizeGrants(Set.of("RULE_WRITE"), Set.of("rules", "audit"));
    assertTrue(grants.contains("RULE_READ"));
    assertTrue(grants.contains("RULE_WRITE"));
    assertTrue(grants.contains("AUDIT_READ"));
    assertTrue(ConsolePermission.valid(grants));

    var menus = ConsoleMenu.resolveMenus("CUSTOM", List.of("rules", "audit"), grants);
    assertEquals(List.of("audit", "rules"), menus);
  }

  @Test
  void sessionKeepsRolePermissionsWhileFilteringSpringRoleAuthorities() {
    var identity =
        new ConsoleIdentity(
            1,
            "admin",
            "hash",
            "ADMIN",
            true,
            0,
            ConsolePermission.grants("ADMIN", List.of()),
            ConsoleMenu.defaultMenusForGrants("ADMIN", List.of()));
    var auth =
        new org.springframework.security.authentication.UsernamePasswordAuthenticationToken(
            identity, null, identity.getAuthorities());
    var session = new SessionController(null).session(auth);
    @SuppressWarnings("unchecked")
    var permissions = (List<String>) session.get("permissions");
    assertEquals("ADMIN", session.get("role"));
    assertTrue(permissions.contains("ROLE_READ"));
    assertTrue(permissions.contains("ROLE_WRITE"));
    assertFalse(permissions.contains("ROLE_ADMIN"));
  }
}
