package com.mt5.lex.risk.security;

import com.mt5.lex.risk.AuditLog;
import java.nio.charset.StandardCharsets;
import java.util.List;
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
  public record Summary(long id, String username, String role, boolean enabled, long revision) {}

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
      insert(env.getProperty("risk.runtime.viewer-user", "viewer"), viewer, "VIEWER");
  }

  @Override
  public ConsoleIdentity loadUserByUsername(String username) {
    return jdbc
        .query(
            """
SELECT u.id,u.username,u.password_hash,u.role,u.enabled,u.revision,
  (SELECT GROUP_CONCAT(permission ORDER BY permission) FROM console_role_grant g WHERE g.role_key=u.role) AS permissions
FROM console_user u WHERE u.username=?
""",
            (rs, i) ->
                new ConsoleIdentity(
                    rs.getLong("id"),
                    rs.getString("username"),
                    rs.getString("password_hash"),
                    rs.getString("role"),
                    rs.getBoolean("enabled"),
                    rs.getLong("revision"),
                    rs.getString("permissions")),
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
        "SELECT id,username,role,enabled,revision FROM console_user ORDER BY username",
        (rs, i) ->
            new Summary(
                rs.getLong(1), rs.getString(2), rs.getString(3), rs.getBoolean(4), rs.getLong(5)));
  }

  @Transactional
  public void create(ConsoleIdentity actor, String username, String password, String role) {
    authorizeManagement(actor);
    insert(username, password, role);
    long id =
        jdbc.queryForObject("SELECT id FROM console_user WHERE username=?", Long.class, username);
    audit.record(actor.getUsername(), "user.create", id);
  }

  @Transactional
  public void updateAccess(
      ConsoleIdentity actor, long id, String role, Boolean enabled, long revision) {
    authorizeManagement(actor);
    if (role == null || enabled == null) throw bad("请选择角色和账号状态");
    requireRole(role);
    if (actor.id() == id && (!enabled || !"ADMIN".equals(role))) throw bad("请使用另一位管理员账号修改自己的管理权限");
    changed(
        jdbc.update(
            "UPDATE console_user SET role=?,enabled=?,revision=revision+1 WHERE id=? AND"
                + " revision=?",
            role,
            enabled,
            id,
            revision));
    if (!role.equals("COMPANY_READER"))
      jdbc.update("DELETE FROM company_reader WHERE user_id=?", id);
    audit.record(actor.getUsername(), "user.access", id);
  }

  @Transactional
  public void resetPassword(ConsoleIdentity actor, long id, long revision, String password) {
    authorizeManagement(actor);
    if (id == actor.id()) throw bad("请通过修改密码更新自己的密码");
    replacePassword(id, revision, password);
    audit.record(actor.getUsername(), "user.reset-password", id);
  }

  @Transactional
  public void changePassword(ConsoleIdentity actor, String oldPassword, String newPassword) {
    var stored = loadUserByUsername(actor.getUsername());
    if (!stored.isEnabled() || stored.revision() != actor.revision())
      throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
    if (oldPassword == null || !passwords.matches(oldPassword, stored.getPassword()))
      throw bad("当前密码不正确");
    replacePassword(actor.id(), actor.revision(), newPassword);
    audit.record(actor.getUsername(), "user.change-password", actor.id());
  }

  private void replacePassword(long id, long revision, String password) {
    changed(
        jdbc.update(
            "UPDATE console_user SET password_hash=?,revision=revision+1 WHERE id=? AND revision=?",
            encode(password),
            id,
            revision));
  }

  void authorizeManagement(ConsoleIdentity actor) {
    lockUserChanges();
    if (!current(actor)
        || actor.getAuthorities().stream().noneMatch(a -> a.getAuthority().equals("ROLE_ADMIN")))
      throw new ResponseStatusException(HttpStatus.FORBIDDEN);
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
