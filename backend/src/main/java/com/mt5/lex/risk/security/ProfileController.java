package com.mt5.lex.risk.security;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.rules.RuleController;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/session/profile")
public class ProfileController {
  private final JdbcTemplate jdbc;
  private final AuditLog audit;

  public ProfileController(JdbcTemplate jdbc, AuditLog audit) {
    this.jdbc = jdbc;
    this.audit = audit;
  }

  record Profile(
      String username,
      String role,
      String displayName,
      boolean alertPopup,
      boolean alertSound,
      long revision) {}

  record Changes(String displayName, Boolean alertPopup, Boolean alertSound, long revision) {}

  @GetMapping
  public Profile read(@AuthenticationPrincipal ConsoleIdentity user) {
    return jdbc.queryForObject(
        """
        SELECT username,role,display_name,alert_popup,alert_sound,profile_revision
          FROM console_user WHERE id=?
        """,
        (rs, i) ->
            new Profile(
                rs.getString(1),
                rs.getString(2),
                rs.getString(3),
                rs.getBoolean(4),
                rs.getBoolean(5),
                rs.getLong(6)),
        user.id());
  }

  @PutMapping
  @Transactional
  public void save(@AuthenticationPrincipal ConsoleIdentity user, @RequestBody Changes input) {
    if (input.displayName() == null
        || input.displayName().length() > 120
        || input.alertPopup() == null
        || input.alertSound() == null)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid profile");
    RuleController.checkRevision(
        jdbc.update(
            """
UPDATE console_user SET display_name=?,alert_popup=?,alert_sound=?,profile_revision=profile_revision+1
 WHERE id=? AND profile_revision=? AND revision=? AND enabled
""",
            input.displayName().strip(),
            input.alertPopup(),
            input.alertSound(),
            user.id(),
            input.revision(),
            user.revision()));
    audit.record(
        user.getUsername(),
        "user.profile",
        user.id(),
        "显示名="
            + input.displayName().strip()
            + "，弹窗="
            + (input.alertPopup() ? "开" : "关")
            + "，声音="
            + (input.alertSound() ? "开" : "关"));
  }
}
