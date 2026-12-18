package com.mt5.lex.risk.reports;

import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.rules.RuleController;
import com.mt5.lex.risk.source.LiveDealerLedger;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.security.Principal;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/exposure-limits")
public class ExposureLimits {
  private static final BigDecimal DEFAULT_LIMIT = new BigDecimal("100000000");
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final JsonValues json;
  private final AuditLog audit;
  private final LiveDealerLedger live;

  public ExposureLimits(JdbcTemplate jdbc, DataMode mode, JsonValues json, AuditLog audit,
      LiveDealerLedger live) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.json = json;
    this.audit = audit;
    this.live = live;
  }

  @GetMapping
  public List<ObjectNode> rows() {
    if (mode.name().equals("LIVE")) {
      var limits = new java.util.HashMap<String, LiveExposure.Limit>();
      jdbc.query("SELECT core_symbol,limit_usd,revision FROM risk_exposure_limit WHERE data_mode='LIVE'",
          rs -> {
            limits.put(rs.getString(1), new LiveExposure.Limit(rs.getBigDecimal(2), rs.getLong(3)));
          });
      return LiveExposure.rows(live.positions(), limits);
    }
    return jdbc.query(
        """
SELECT r.payload,l.limit_usd,l.revision FROM report_row r
LEFT JOIN risk_exposure_limit l ON l.data_mode='DEMO' AND l.core_symbol=r.payload->>'$.core'
WHERE r.dataset='hub-symrisk' AND r.section_name='symbol-exposure-monitor' ORDER BY r.id
""",
        (rs, i) -> {
          var row = (ObjectNode) json.parse(rs.getString(1));
          long revision = rs.getLong(3);
          row.put("revision", revision);
          if (revision == 0) return row;
          var custom = rs.getBigDecimal(2);
          var limit = custom == null ? DEFAULT_LIMIT : custom;
          var pct =
              row.required("absUsd")
                  .decimalValue()
                  .movePointRight(2)
                  .divide(limit, 1, RoundingMode.HALF_UP);
          row.put("limitUsd", limit);
          row.put("limitSource", custom == null ? "def" : "sym");
          row.put("utilisationPct", pct);
          BigDecimal absolute = row.required("absUsd").decimalValue();
          row.put("status", status(absolute, limit));
          return row;
        });
  }

  static String status(BigDecimal absolute, BigDecimal limit) {
    if (absolute.compareTo(limit) >= 0) return "breach";
    return absolute.compareTo(limit.multiply(new BigDecimal("0.9"))) >= 0 ? "warn" : "ok";
  }

  public record Change(BigDecimal limitUsd, long revision) {}

  @PutMapping("/{core}")
  @Transactional
  public void save(@PathVariable String core, @RequestBody Change c, Principal actor) {
    if (core.isBlank() || core.length() > 128
        || c.revision() < 0
        || c.limitUsd() != null
            && (c.limitUsd().signum() <= 0
                || c.limitUsd().scale() > 6
                || c.limitUsd().precision() - c.limitUsd().scale() > 20))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid USD limit");
    int inserted;
    if (mode.name().equals("LIVE")) {
      if (rows().stream().noneMatch(row -> row.path("core").asText().equals(core)))
        throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown Live core symbol");
      inserted = jdbc.update(
          "INSERT INTO risk_exposure_limit(data_mode,core_symbol) VALUES('LIVE',?)"
              + " ON DUPLICATE KEY UPDATE revision=risk_exposure_limit.revision", core);
    } else {
      inserted = jdbc.update(
            """
INSERT INTO risk_exposure_limit(data_mode,core_symbol)
SELECT 'DEMO',payload->>'$.core' FROM report_row
WHERE dataset='hub-symrisk' AND section_name='symbol-exposure-monitor' AND payload->>'$.core'=?
ON DUPLICATE KEY UPDATE revision=risk_exposure_limit.revision
""",
            core);
    }
    if (inserted == 0
        && jdbc.queryForObject(
                "SELECT COUNT(*) FROM risk_exposure_limit WHERE data_mode=? AND core_symbol=?",
                Integer.class,
                mode.name(),
                core)
            == 0) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    RuleController.checkRevision(
        jdbc.update(
            "UPDATE risk_exposure_limit SET limit_usd=?,revision=revision+1 WHERE data_mode=? AND"
                + " core_symbol=? AND revision=?",
            c.limitUsd(),
            mode.name(),
            core,
            c.revision()));
    String reset = mode.name().equals("LIVE") ? "清除限额" : "恢复默认 " + DEFAULT_LIMIT;
    audit.record(
        actor.getName(),
        "limit.update." + core,
        0L,
        "核心品种=" + core + "，限额 USD=" + (c.limitUsd() == null ? reset : c.limitUsd()));
  }
}
