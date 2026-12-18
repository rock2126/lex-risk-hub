package com.mt5.lex.risk.security;

import com.mt5.lex.risk.AuditLog;
import java.util.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/roles")
public class RoleController {
  public record Role(
      String key,
      String label,
      boolean systemRole,
      long revision,
      List<String> grants,
      List<String> menus) {}

  public record Changes(
      String key, String label, Set<String> grants, Set<String> menus, long revision) {}

  private final JdbcTemplate jdbc;
  private final ConsoleUsers users;
  private final AuditLog audit;

  public RoleController(JdbcTemplate jdbc, ConsoleUsers users, AuditLog audit) {
    this.jdbc = jdbc;
    this.users = users;
    this.audit = audit;
  }

  @GetMapping("/permissions")
  public List<ConsolePermission.Option> permissions() {
    return ConsolePermission.options();
  }

  @GetMapping("/menus")
  public List<ConsoleMenu.Option> menus() {
    return ConsoleMenu.options();
  }

  @GetMapping
  @Transactional(readOnly = true)
  public List<Role> list() {
    return jdbc.query(
        """
        SELECT r.role_key,r.label,r.system_role,r.revision,
               (SELECT GROUP_CONCAT(g.permission ORDER BY g.permission)
                FROM console_role_grant g WHERE g.role_key=r.role_key) AS grants_list,
               (SELECT GROUP_CONCAT(m.menu_key ORDER BY m.menu_key)
                FROM console_role_menu m WHERE m.role_key=r.role_key) AS menus_list
        FROM console_role r
        ORDER BY r.system_role DESC,r.role_key
        """,
        (rs, i) -> {
          String key = rs.getString("role_key");
          String grants = rs.getString("grants_list");
          String menus = rs.getString("menus_list");
          List<String> effectiveGrants =
              ConsolePermission.grants(
                  key, grants == null || grants.isBlank() ? List.of() : List.of(grants.split(",")));
          List<String> storedMenus =
              menus == null || menus.isBlank() ? List.of() : List.of(menus.split(","));
          List<String> effectiveMenus =
              ConsoleMenu.resolveMenus(key, storedMenus, effectiveGrants);
          return new Role(
              key,
              rs.getString("label"),
              rs.getBoolean("system_role"),
              rs.getLong("revision"),
              effectiveGrants,
              effectiveMenus);
        });
  }

  @PostMapping
  @Transactional
  public void create(@AuthenticationPrincipal ConsoleIdentity actor, @RequestBody Changes input) {
    users.authorizeRoleManagement(actor);
    Set<String> normalizedGrants = normalizeGrants(input.grants(), input.menus());
    List<String> normalizedMenus = normalizeMenus(input.menus(), normalizedGrants);
    validate(input.label(), normalizedGrants, normalizedMenus);
    if (input.key() == null || !input.key().matches("[A-Z][A-Z0-9_]{1,31}"))
      throw bad("请输入 2–32 位大写角色标识");
    if (Set.of("READ", "WRITE", "VIEWER").contains(input.key())) throw bad("该角色标识由系统保留");
    ConsoleUsers.requireDelegable(actor, normalizedGrants, normalizedMenus);
    try {
      jdbc.update(
          "INSERT INTO console_role(role_key,label) VALUES(?,?)",
          input.key(),
          input.label().strip());
    } catch (DuplicateKeyException e) {
      throw conflict("角色标识已存在");
    }
    saveGrants(input.key(), normalizedGrants);
    saveMenus(input.key(), normalizedMenus);
    audit.record(
        actor.getUsername(),
        "role.create",
        input.key(),
        "名称="
            + input.label().strip()
            + "，菜单="
            + normalizedMenus.size()
            + "项，权限="
            + String.join(",", normalizedGrants));
  }

  @PutMapping("/{key}")
  @Transactional
  public void update(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @PathVariable String key,
      @RequestBody Changes input) {
    users.authorizeRoleManagement(actor);
    Set<String> normalizedGrants = normalizeGrants(input.grants(), input.menus());
    List<String> normalizedMenus = normalizeMenus(input.menus(), normalizedGrants);
    validate(input.label(), normalizedGrants, normalizedMenus);
    checkExisting(actor, key);
    ConsoleUsers.requireDelegable(actor, normalizedGrants, normalizedMenus);
    int changed =
        jdbc.update(
            "UPDATE console_role SET label=?,revision=revision+1 WHERE role_key=? AND"
                + " system_role=FALSE AND revision=?",
            input.label().strip(),
            key,
            input.revision());
    if (changed != 1) throw conflict("角色不可修改或版本已变更");
    jdbc.update("DELETE FROM console_role_grant WHERE role_key=?", key);
    jdbc.update("DELETE FROM console_role_menu WHERE role_key=?", key);
    saveGrants(key, normalizedGrants);
    saveMenus(key, normalizedMenus);
    jdbc.update("UPDATE console_user SET revision=revision+1 WHERE role=?", key);
    audit.record(
        actor.getUsername(),
        "role.update",
        key,
        "名称="
            + input.label().strip()
            + "，菜单="
            + normalizedMenus.size()
            + "项，权限="
            + String.join(",", normalizedGrants));
  }

  @DeleteMapping("/{key}")
  @Transactional
  public void remove(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @PathVariable String key,
      @RequestParam long revision) {
    users.authorizeRoleManagement(actor);
    checkExisting(actor, key);
    if (jdbc.queryForObject("SELECT COUNT(*) FROM console_user WHERE role=?", Integer.class, key)
        > 0) throw conflict("角色仍有用户使用");
    if (jdbc.update(
            "DELETE FROM console_role WHERE role_key=? AND system_role=FALSE AND revision=?",
            key,
            revision)
        != 1) throw conflict("角色不可删除或版本已变更");
    audit.record(actor.getUsername(), "role.delete", key, "删除角色 " + key);
  }

  private void checkExisting(ConsoleIdentity actor, String key) {
    if (!key.matches("[A-Z][A-Z0-9_]{1,31}")) throw bad("角色标识无效");
    users.checkRoleAccess(actor, key);
  }

  private void saveGrants(String key, Set<String> grants) {
    jdbc.batchUpdate(
        "INSERT INTO console_role_grant(role_key,permission) VALUES(?,?)",
        grants.stream().sorted().map(g -> new Object[] {key, g}).toList());
  }

  private void saveMenus(String key, List<String> menus) {
    if (menus.isEmpty()) return;
    jdbc.batchUpdate(
        "INSERT INTO console_role_menu(role_key,menu_key) VALUES(?,?)",
        menus.stream().sorted().map(m -> new Object[] {key, m}).toList());
  }

  static Set<String> normalizeGrants(Set<String> grants, Set<String> menus) {
    var result = new LinkedHashSet<String>();
    if (grants != null) {
      for (String g : grants) {
        if (g != null && !g.isBlank()) result.add(g);
      }
    }
    if (menus != null) {
      result.addAll(ConsoleMenu.requiredReadPermissions(menus));
    }
    return result;
  }

  static List<String> normalizeMenus(Set<String> menus, Set<String> grants) {
    if (menus == null) return ConsoleMenu.defaultMenusForGrants("CUSTOM", grants);
    return menus.stream().filter(Objects::nonNull).distinct().sorted().toList();
  }

  private static void validate(String label, Set<String> grants, List<String> menus) {
    if (label == null
        || label.isBlank()
        || label.length() > 100
        || !ConsolePermission.valid(grants)
        || !ConsoleMenu.validKeys(menus))
      throw bad("角色名称、可见菜单或权限组合无效，写入/编辑权限须配套查看权限");
  }

  private static ResponseStatusException bad(String s) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, s);
  }

  private static ResponseStatusException conflict(String s) {
    return new ResponseStatusException(HttpStatus.CONFLICT, s);
  }
}
