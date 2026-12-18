package com.mt5.lex.risk.security;

import com.mt5.lex.risk.AuditLog;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.env.Environment;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.userdetails.*;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class ConsoleUsers implements UserDetailsService, ApplicationRunner {
  public record Summary(
      long id,
      String username,
      String role,
      boolean enabled,
      long revision,
      boolean customAccess,
      List<String> grants,
      List<String> menus) {}

  private final JdbcTemplate jdbc;
  private final PasswordEncoder passwords;
  private final Environment env;
  private final AuditLog audit;

  public ConsoleUsers(
      JdbcTemplate jdbc, PasswordEncoder passwords, Environment env, AuditLog audit) {
    this.jdbc = jdbc;
    this.passwords = passwords;
    this.env = env;
    this.audit = audit;
  }

  @Override
  @Transactional
  public void run(ApplicationArguments args) {
    lockUserChanges();
    if (jdbc.queryForObject("SELECT COUNT(*) FROM console_user", Long.class) > 0) return;
    insert(
        env.getProperty("risk.runtime.admin-user", "admin"),
        env.getRequiredProperty("risk.runtime.admin-password"),
        "ADMIN");
    String viewer = env.getProperty("risk.runtime.viewer-password", "");
    if (!viewer.isEmpty())
      insert(env.getProperty("risk.runtime.viewer-user", "viewer"), viewer, "GUEST");
  }

  @Override
  public ConsoleIdentity loadUserByUsername(String username) {
    return jdbc
        .query(
            """
SELECT u.id,u.username,u.password_hash,u.role,u.enabled,u.revision,u.custom_access,
  (SELECT GROUP_CONCAT(permission ORDER BY permission) FROM console_role_grant g WHERE g.role_key=u.role) AS role_permissions,
  (SELECT GROUP_CONCAT(menu_key ORDER BY menu_key) FROM console_role_menu m WHERE m.role_key=u.role) AS role_menus,
  (SELECT GROUP_CONCAT(permission ORDER BY permission) FROM console_user_grant ug WHERE ug.user_id=u.id) AS user_permissions,
  (SELECT GROUP_CONCAT(menu_key ORDER BY menu_key) FROM console_user_menu um WHERE um.user_id=u.id) AS user_menus
FROM console_user u WHERE u.username=?
""",
            (rs, i) -> {
              String role = rs.getString("role");
              boolean custom = rs.getBoolean("custom_access") && !"ADMIN".equals(role);
              List<String> effectiveGrants =
                  custom
                      ? userGrants(role, rs.getString("user_permissions"))
                      : ConsolePermission.grants(role, splitCsv(rs.getString("role_permissions")));
              List<String> effectiveMenus =
                  custom
                      ? ConsoleMenu.resolveMenus(
                          "CUSTOM", splitCsv(rs.getString("user_menus")), effectiveGrants)
                      : ConsoleMenu.resolveMenus(
                          role, splitCsv(rs.getString("role_menus")), effectiveGrants);
              return new ConsoleIdentity(
                  rs.getLong("id"),
                  rs.getString("username"),
                  rs.getString("password_hash"),
                  role,
                  rs.getBoolean("enabled"),
                  rs.getLong("revision"),
                  effectiveGrants,
                  effectiveMenus);
            },
            username)
        .stream()
        .findFirst()
        .orElseThrow(() -> new UsernameNotFoundException("Unknown user"));
  }

  public boolean current(ConsoleIdentity identity) {
    return jdbc.queryForObject(
            "SELECT COUNT(*) FROM console_user WHERE id=? AND enabled AND revision=?",
            Integer.class,
            identity.id(),
            identity.revision())
        == 1;
  }

  public List<Summary> list() {
    return jdbc.query(
        """
SELECT u.id,u.username,u.role,u.enabled,u.revision,u.custom_access,
  (SELECT GROUP_CONCAT(permission ORDER BY permission) FROM console_role_grant g WHERE g.role_key=u.role) AS role_permissions,
  (SELECT GROUP_CONCAT(menu_key ORDER BY menu_key) FROM console_role_menu m WHERE m.role_key=u.role) AS role_menus,
  (SELECT GROUP_CONCAT(permission ORDER BY permission) FROM console_user_grant ug WHERE ug.user_id=u.id) AS user_permissions,
  (SELECT GROUP_CONCAT(menu_key ORDER BY menu_key) FROM console_user_menu um WHERE um.user_id=u.id) AS user_menus
FROM console_user u ORDER BY u.username
""",
        (rs, i) -> {
          String role = rs.getString("role");
          boolean custom = rs.getBoolean("custom_access") && !"ADMIN".equals(role);
          List<String> effectiveGrants =
              custom
                  ? userGrants(role, rs.getString("user_permissions"))
                  : ConsolePermission.grants(role, splitCsv(rs.getString("role_permissions")));
          List<String> effectiveMenus =
              custom
                  ? ConsoleMenu.resolveMenus(
                      "CUSTOM", splitCsv(rs.getString("user_menus")), effectiveGrants)
                  : ConsoleMenu.resolveMenus(
                      role, splitCsv(rs.getString("role_menus")), effectiveGrants);
          return new Summary(
              rs.getLong("id"),
              rs.getString("username"),
              role,
              rs.getBoolean("enabled"),
              rs.getLong("revision"),
              custom,
              effectiveGrants,
              effectiveMenus);
        });
  }

  @Transactional
  public void create(
      ConsoleIdentity actor,
      String username,
      String password,
      String role,
      Boolean customAccess,
      Set<String> grants,
      Set<String> menus) {
    authorizeUserManagement(actor);
    requireRole(role);
    boolean useCustom = Boolean.TRUE.equals(customAccess) && !"ADMIN".equals(role);
    Set<String> normalizedGrants = Set.of();
    List<String> normalizedMenus = List.of();
    if (useCustom) {
      normalizedGrants = RoleController.normalizeGrants(grants, menus);
      normalizedMenus = RoleController.normalizeMenus(menus, normalizedGrants);
      validateCustomAccess(normalizedGrants, normalizedMenus);
    }
    checkAssignment(actor, role, useCustom, normalizedGrants, normalizedMenus);
    insert(username, password, role);
    long id =
        jdbc.queryForObject("SELECT id FROM console_user WHERE username=?", Long.class, username);
    if (useCustom) {
      jdbc.update("UPDATE console_user SET custom_access=TRUE WHERE id=?", id);
      saveUserAccess(id, normalizedGrants, normalizedMenus);
    }
    String detail =
        "用户名="
            + username
            + "，角色="
            + role
            + (useCustom
                ? "，独立权限=启用，菜单=" + normalizedMenus.size() + "项，权限=" + String.join(",", normalizedGrants)
                : "，继承角色权限");
    audit.record(actor.getUsername(), "user.create", id, detail);
  }

  @Transactional
  public void updateAccess(
      ConsoleIdentity actor,
      long id,
      String role,
      Boolean enabled,
      Boolean customAccess,
      Set<String> grants,
      Set<String> menus,
      long revision) {
    authorizeUserManagement(actor);
    if (role == null || enabled == null) throw bad("请选择角色和账号状态");
    requireRole(role);
    checkTarget(actor, id);
    if (actor.id() == id && (!enabled || !"ADMIN".equals(role))) throw bad("请使用另一位管理员账号修改自己的管理权限");
    boolean useCustom = Boolean.TRUE.equals(customAccess) && !"ADMIN".equals(role);
    Set<String> normalizedGrants = Set.of();
    List<String> normalizedMenus = List.of();
    if (useCustom) {
      normalizedGrants = RoleController.normalizeGrants(grants, menus);
      normalizedMenus = RoleController.normalizeMenus(menus, normalizedGrants);
      validateCustomAccess(normalizedGrants, normalizedMenus);
    }
    checkAssignment(actor, role, useCustom, normalizedGrants, normalizedMenus);
    changed(
        jdbc.update(
            "UPDATE console_user SET role=?,enabled=?,custom_access=?,revision=revision+1 WHERE"
                + " id=? AND revision=?",
            role,
            enabled,
            useCustom,
            id,
            revision));
    jdbc.update("DELETE FROM console_user_grant WHERE user_id=?", id);
    jdbc.update("DELETE FROM console_user_menu WHERE user_id=?", id);
    if (useCustom) {
      saveUserAccess(id, normalizedGrants, normalizedMenus);
    }
    if (!role.equals("COMPANY_READER"))
      jdbc.update("DELETE FROM company_reader WHERE user_id=?", id);
    String targetName =
        jdbc.queryForObject("SELECT username FROM console_user WHERE id=?", String.class, id);
    String detail =
        "用户名="
            + targetName
            + "，角色="
            + role
            + "，状态="
            + (enabled ? "启用" : "停用")
            + (useCustom
                ? "，独立权限=启用，菜单=" + normalizedMenus.size() + "项，权限=" + String.join(",", normalizedGrants)
                : "，继承角色权限");
    audit.record(actor.getUsername(), "user.access", id, detail);
  }

  @Transactional
  public void resetPassword(ConsoleIdentity actor, long id, long revision, String password) {
    authorizeUserManagement(actor);
    if (id == actor.id()) throw bad("请通过修改密码更新自己的密码");
    checkTarget(actor, id);
    replacePassword(id, revision, password);
    String targetName =
        jdbc.queryForObject("SELECT username FROM console_user WHERE id=?", String.class, id);
    audit.record(actor.getUsername(), "user.reset-password", id, "重置用户 " + targetName + " 的登录密码");
  }

  @Transactional
  public void changePassword(ConsoleIdentity actor, String oldPassword, String newPassword) {
    var stored = loadUserByUsername(actor.getUsername());
    if (!stored.isEnabled() || stored.revision() != actor.revision())
      throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
    if (oldPassword == null || !passwords.matches(oldPassword, stored.getPassword()))
      throw bad("当前密码不正确");
    replacePassword(actor.id(), actor.revision(), newPassword);
    audit.record(actor.getUsername(), "user.change-password", actor.id(), "用户自行修改登录密码");
  }

  private void replacePassword(long id, long revision, String password) {
    changed(
        jdbc.update(
            "UPDATE console_user SET password_hash=?,revision=revision+1 WHERE id=? AND revision=?",
            encode(password),
            id,
            revision));
  }

  private void saveUserAccess(long userId, Set<String> grants, List<String> menus) {
    if (!grants.isEmpty()) {
      jdbc.batchUpdate(
          "INSERT INTO console_user_grant(user_id,permission) VALUES(?,?)",
          grants.stream().sorted().map(g -> new Object[] {userId, g}).toList());
    }
    if (!menus.isEmpty()) {
      jdbc.batchUpdate(
          "INSERT INTO console_user_menu(user_id,menu_key) VALUES(?,?)",
          menus.stream().sorted().map(m -> new Object[] {userId, m}).toList());
    }
  }

  private static void validateCustomAccess(Set<String> grants, List<String> menus) {
    if (!ConsolePermission.valid(grants) || !ConsoleMenu.validKeys(menus))
      throw bad("用户可见菜单或读写编辑权限组合无效，写入/编辑权限须配套查看权限");
  }

  void authorizeManagement(ConsoleIdentity actor) {
    lockUserChanges();
    if (!current(actor) || !isAdmin(actor))
      throw new ResponseStatusException(HttpStatus.FORBIDDEN);
  }

  void authorizeUserManagement(ConsoleIdentity actor) {
    lockUserChanges();
    if (!current(actor)
        || actor.getAuthorities().stream()
            .noneMatch(
                a ->
                    a.getAuthority().equals("ROLE_ADMIN")
                        || a.getAuthority().equals("USER_WRITE")))
      throw new ResponseStatusException(HttpStatus.FORBIDDEN);
  }

  void authorizeRoleManagement(ConsoleIdentity actor) {
    lockUserChanges();
    if (!current(actor)
        || actor.getAuthorities().stream()
            .noneMatch(
                a ->
                    a.getAuthority().equals("ROLE_ADMIN")
                        || a.getAuthority().equals("ROLE_WRITE")))
      throw new ResponseStatusException(HttpStatus.FORBIDDEN);
  }

  private static boolean isAdmin(ConsoleIdentity actor) {
    return actor.getAuthorities().stream().anyMatch(a -> a.getAuthority().equals("ROLE_ADMIN"));
  }

  private static List<String> userGrants(String role, String raw) {
    return ConsolePermission.grants(
        "COMPANY_READER".equals(role) ? role : "CUSTOM", splitCsv(raw));
  }

  // The user guard is held when reading the current and proposed privileges.
  private void checkTarget(ConsoleIdentity actor, long id) {
    if (isAdmin(actor)) return;
    var username = jdbc.queryForList("SELECT username FROM console_user WHERE id=?", String.class, id);
    if (username.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    var target = loadUserByUsername(username.get(0));
    restrictRole(actor, target.role());
    requireDelegable(
        actor,
        target.getAuthorities().stream().map(a -> a.getAuthority())
            .filter(ConsolePermission::isKnown).toList(),
        target.menus());
  }

  private void checkAssignment(ConsoleIdentity actor, String role, boolean custom,
      Set<String> grants, List<String> menus) {
    if (custom && "COMPANY_READER".equals(role)) throw bad("公司风控只读账号仅可配置公司数据权限");
    if (isAdmin(actor)) return;
    restrictRole(actor, role);
    if (custom) requireDelegable(actor, grants, menus);
    else checkRoleAccess(actor, role);
  }

  private static void restrictRole(ConsoleIdentity actor, String role) {
    if (!isAdmin(actor) && Set.of("ADMIN", "COMPANY_READER").contains(role))
      throw new ResponseStatusException(HttpStatus.FORBIDDEN, "该角色仅可由管理员分配和维护");
  }

  void checkRoleAccess(ConsoleIdentity actor, String role) {
    if (isAdmin(actor)) return;
    restrictRole(actor, role);
    var grants = ConsolePermission.grants(role, jdbc.queryForList(
        "SELECT permission FROM console_role_grant WHERE role_key=?", String.class, role));
    var menus = jdbc.queryForList(
        "SELECT menu_key FROM console_role_menu WHERE role_key=?", String.class, role);
    requireDelegable(actor, grants, ConsoleMenu.resolveMenus(role, menus, grants));
  }

  static void requireDelegable(ConsoleIdentity actor, Collection<String> grants,
      Collection<String> menus) {
    if (!actor.mayDelegate(grants, menus))
      throw new ResponseStatusException(HttpStatus.FORBIDDEN, "不能分配或修改超出自身范围的权限");
  }

  private static List<String> splitCsv(String raw) {
    if (raw == null || raw.isBlank()) return List.of();
    return List.of(raw.split(","));
  }

  private void lockUserChanges() {
    jdbc.queryForObject("SELECT id FROM console_user_guard WHERE id=1 FOR UPDATE", Integer.class);
  }

  private void insert(String username, String password, String role) {
    if (username == null
        || username.isBlank()
        || username.length() > 120
        || !username.equals(username.strip())
        || username.chars().anyMatch(Character::isISOControl)
        || role == null) throw bad("请输入有效用户名和角色");
    requireRole(role);
    try {
      jdbc.update(
          "INSERT INTO console_user(username,password_hash,role) VALUES(?,?,?)",
          username,
          encode(password),
          role);
    } catch (DuplicateKeyException duplicate) {
      throw new ResponseStatusException(HttpStatus.CONFLICT, "用户名已存在");
    }
  }

  private void requireRole(String key) {
    if (key == null || !key.matches("[A-Z][A-Z0-9_]{1,31}")) throw bad("角色标识无效");
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM console_role WHERE role_key=?", Integer.class, key)
        != 1) throw bad("角色不存在");
  }

  private String encode(String password) {
    if (password == null
        || password.length() < 12
        || password.getBytes(StandardCharsets.UTF_8).length > 72)
      throw bad("密码至少 12 个字符，UTF-8 编码最多 72 字节");
    return passwords.encode(password);
  }

  private static void changed(int rows) {
    if (rows != 1) throw new ResponseStatusException(HttpStatus.CONFLICT, "账号已变更，请刷新后重试");
  }

  private static ResponseStatusException bad(String message) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
  }
}
