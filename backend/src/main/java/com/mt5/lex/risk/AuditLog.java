package com.mt5.lex.risk;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public record AuditLog(JdbcTemplate jdbc, DataMode mode) {
  public void record(String actor, String action, long id) {
    record(actor, action, String.valueOf(id));
  }

  public void record(String actor, String action, String id) {
    jdbc.update(
        "INSERT INTO risk_audit(actor,action,entity_id,data_mode) VALUES(?,?,?,?)",
        actor,
        action,
        id,
        mode.name());
  }
}
