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
      String key, String label, boolean systemRole, long revision, List<String> grants) {}

  public record Changes(String key, String label, Set<String> grants, long revision) {}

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

  @GetMapping
  @Transactional(readOnly = true)
  public List<Role> list() {
    return jdbc.query(
        """
        SELECT r.role_key,r.label,r.system_role,r.revision,
               GROUP_CONCAT(g.permission ORDER BY g.permission) AS grants_list
        FROM console_role r LEFT JOIN console_role_grant g ON g.role_key=r.role_key
        GROUP BY r.role_key ORDER BY r.system_role DESC,r.role_key
        """,
        (rs, i) -> {
          String key = rs.getString("role_key"), grants = rs.getString("grants_list");
          return new Role(
              key,
              rs.getString("label"),
              rs.getBoolean("system_role"),
              rs.getLong("revision"),
              ConsolePermission.grants(
                  key, grants == null ? List.of() : List.of(grants.split(","))));
        });
  }

  @PostMapping
  @Transactional
  public void create(@AuthenticationPrincipal ConsoleIdentity actor, @RequestBody Changes input) {
    users.authorizeManagement(actor);
    validate(input);
    if (input.key() == null || !input.key().matches("[A-Z][A-Z0-9_]{1,31}"))
      throw bad("请输入 2–32 位大写角色标识");
    try {
      jdbc.update(
          "INSERT INTO console_role(role_key,label) VALUES(?,?)",
          input.key(),
          input.label().strip());
    } catch (DuplicateKeyException e) {
      throw conflict("角色标识已存在");
    }
    saveGrants(input.key(), input.grants());
    audit.record(actor.getUsername(), "role.create", input.key());
  }

  @PutMapping("/{key}")
  @Transactional
  public void update(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @PathVariable String key,
      @RequestBody Changes input) {
    users.authorizeManagement(actor);
    validate(input);
    int changed =
        jdbc.update(
            "UPDATE console_role SET label=?,revision=revision+1 WHERE role_key=? AND"
                + " system_role=FALSE AND revision=?",
            input.label().strip(),
            key,
            input.revision());
    if (changed != 1) throw conflict("角色不可修改或版本已变更");
    jdbc.update("DELETE FROM console_role_grant WHERE role_key=?", key);
    saveGrants(key, input.grants());
    jdbc.update("UPDATE console_user SET revision=revision+1 WHERE role=?", key);
    audit.record(actor.getUsername(), "role.update", key);
  }

  @DeleteMapping("/{key}")
  @Transactional
  public void remove(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @PathVariable String key,
      @RequestParam long revision) {
    users.authorizeManagement(actor);
    if (jdbc.queryForObject("SELECT COUNT(*) FROM console_user WHERE role=?", Integer.class, key)
        > 0) throw conflict("角色仍有用户使用");
    if (jdbc.update(
            "DELETE FROM console_role WHERE role_key=? AND system_role=FALSE AND revision=?",
            key,
            revision)
        != 1) throw conflict("角色不可删除或版本已变更");
    audit.record(actor.getUsername(), "role.delete", key);
  }

  private void saveGrants(String key, Set<String> grants) {
    jdbc.batchUpdate(
        "INSERT INTO console_role_grant(role_key,permission) VALUES(?,?)",
        grants.stream().sorted().map(g -> new Object[] {key, g}).toList());
  }

  private static void validate(Changes input) {
    if (input.label() == null
        || input.label().isBlank()
        || input.label().length() > 100
        || input.grants() == null
        || input.grants().contains(null)
        || !ConsolePermission.valid(input.grants())) throw bad("角色名称或权限组合无效，操作权限须配套查看权限");
  }

  private static ResponseStatusException bad(String s) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, s);
  }

  private static ResponseStatusException conflict(String s) {
    return new ResponseStatusException(HttpStatus.CONFLICT, s);
  }
}
