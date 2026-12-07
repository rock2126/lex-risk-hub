package com.mt5.lex.risk.alerts;

import com.mt5.lex.risk.DataMode;
import java.time.LocalDate;
import java.util.HashMap;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
public class DashboardController {
  private final JdbcTemplate jdbc;
  private final NamedParameterJdbcTemplate alerts;
  private final DataMode mode;

  public DashboardController(JdbcTemplate jdbc, DataMode mode) {
    this.jdbc = jdbc;
    this.alerts = new NamedParameterJdbcTemplate(jdbc);
    this.mode = mode;
  }

  @GetMapping("/dashboard")
  @Transactional(readOnly = true)
  public Map<String, Object> dashboard(
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      @RequestParam(defaultValue = "false") boolean week) {
    var params = new HashMap<String, Object>();
    params.put("mode", mode.name());
    LocalDate asOf =
        jdbc.queryForObject(
            mode.name().equals("DEMO")
                ? "SELECT COALESCE(DATE(MAX(occurred_at)),UTC_DATE()) FROM retained_risk_alert WHERE"
                      + " data_mode='DEMO'"
                : "SELECT UTC_DATE()",
            LocalDate.class);
    if (week && from == null && to == null) {
      from = asOf.minusDays(6);
      to = asOf;
    }
    String where = AlertFilter.dateRange(from, to).conditions(params);
    String trendLimit = from == null && to == null ? " LIMIT 30" : "";
    return Map.of(
        "asOf",
        asOf,
        "period",
        Map.of("from", from == null ? "" : from.toString(), "to", to == null ? "" : to.toString()),
        "sources",
        jdbc.queryForList(
            "SELECT id,name,platform,mode,source_as_of AS sourceAsOf,last_success_at AS"
                + " lastSuccessAt,last_error AS lastError FROM risk_source WHERE mode=? ORDER BY"
                + " id",
            mode.name()),
        "rules",
        jdbc.queryForObject(
            "SELECT COUNT(*) FROM risk_rule WHERE enabled=true AND source_id IN (SELECT id FROM"
                + " risk_source WHERE mode=?)",
            Long.class,
            mode.name()),
        "activity",
        jdbc.queryForMap(
            """
SELECT COALESCE(SUM(occurred_at >= ? AND occurred_at < ?),0) AS todayAlerts,
       COUNT(DISTINCT NULLIF(account_login,'')) AS alertedAccounts,
       COALESCE(SUM(status IN ('handled','ignored'))/NULLIF(COUNT(*),0),0) AS resolutionRate
FROM retained_risk_alert WHERE data_mode=?
""",
            asOf.atStartOfDay(),
            asOf.plusDays(1).atStartOfDay(),
            mode.name()),
        "distribution",
        alerts.queryForList(
            "SELECT rule_type AS ruleType, MAX(rule_type_name) AS ruleTypeName, COUNT(*) AS total"
                + " FROM alert_console"
                + where
                + " GROUP BY rule_type ORDER BY total DESC,rule_type",
            params),
        "latest",
        jdbc.queryForList(
            """
SELECT id,summary,priority,status,occurred_at AS occurredAt,source_name AS sourceName,
       rule_type AS ruleType,rule_type_name AS ruleTypeName,trade_account AS tradeAccount,
       symbol, value_text AS valueText FROM alert_console
WHERE data_mode=? ORDER BY occurred_at DESC,id DESC LIMIT 10
""",
            mode.name()),
        "queues",
        jdbc.queryForList(
            "SELECT status,COUNT(*) AS total FROM retained_risk_alert WHERE data_mode=? GROUP BY status",
            mode.name()),
        "trend",
        alerts.queryForList(
            "SELECT DATE(occurred_at) AS day,COUNT(*) AS total FROM retained_risk_alert"
                + where
                + " GROUP BY DATE(occurred_at) ORDER BY day DESC"
                + trendLimit,
            params));
  }
}
