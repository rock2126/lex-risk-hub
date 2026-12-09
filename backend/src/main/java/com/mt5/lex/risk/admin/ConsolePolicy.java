package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import java.security.Principal;
import java.time.ZoneId;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
public class ConsolePolicy {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;

  public ConsolePolicy(JdbcTemplate jdbc, DataMode mode, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
  }

  public record Policy(
      String timezone,
      int retentionDays,
      int refreshSec,
      int stormLimitPerMin,
      boolean frontendPush,
      boolean sound,
      boolean desktopNotify,
      long revision) {}

  @GetMapping({"/api/session/policy", "/api/admin/policy"})
  public Policy read() {
    return jdbc.queryForObject(
        "SELECT * FROM console_policy WHERE data_mode=?",
        (r, i) ->
            new Policy(
                r.getString("timezone"),
                r.getInt("retention_days"),
                r.getInt("refresh_sec"),
                r.getInt("storm_per_min"),
                r.getBoolean("frontend_push"),
                r.getBoolean("sound"),
                r.getBoolean("desktop_notify"),
                r.getLong("revision")),
        mode.name());
  }

  @PutMapping("/api/admin/policy")
  @Transactional
  public void save(@RequestBody Policy p, Principal actor) {
    if (p.timezone() == null
        || !ZoneId.getAvailableZoneIds().contains(p.timezone())
        || p.refreshSec() < 1
        || p.refreshSec() > 86400
        || p.retentionDays() < 1
        || p.retentionDays() > 3650
        || p.stormLimitPerMin() < 1
        || p.stormLimitPerMin() > 10000)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid workspace policy");
    RuleController.checkRevision(
        jdbc.update(
            "UPDATE console_policy SET"
                + " timezone=?,retention_days=?,refresh_sec=?,storm_per_min=?,frontend_push=?,sound=?,desktop_notify=?,revision=revision+1"
                + " WHERE data_mode=? AND revision=?",
            p.timezone(),
            p.retentionDays(),
            p.refreshSec(),
            p.stormLimitPerMin(),
            p.frontendPush(),
            p.sound(),
            p.desktopNotify(),
            mode.name(),
            p.revision()));
    audit.record(
        actor.getName(),
        "policy.update",
        0L,
        "时区="
            + p.timezone()
            + "，刷新="
            + p.refreshSec()
            + "s，保留="
            + p.retentionDays()
            + "天，限流="
            + p.stormLimitPerMin()
            + "/min，网页推送="
            + (p.frontendPush() ? "开" : "关")
            + "，提示音="
            + (p.sound() ? "开" : "关")
            + "，桌面通知="
            + (p.desktopNotify() ? "开" : "关"));
  }
}
