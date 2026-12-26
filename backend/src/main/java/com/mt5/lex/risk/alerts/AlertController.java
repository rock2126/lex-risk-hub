package com.mt5.lex.risk.alerts;

import tools.jackson.databind.JsonNode;
import com.mt5.lex.risk.*;
import com.mt5.lex.risk.rules.RuleController;
import com.mt5.lex.risk.security.CompanyVisibility;
import java.security.Principal;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api")
public class AlertController {
  private final com.mt5.lex.risk.DataMode mode;
  static final String COLUMNS =
      """
SELECT id,source_id AS sourceId,rule_type AS ruleType,status,priority,summary,account_login AS login,
       symbol,occurred_at AS occurredAt,revision,note,handled_by AS handledBy,product,source_name AS sourceName,
       platform,rule_type_name AS ruleTypeName,rule_name AS ruleName,trade_account AS tradeAccount,
       account_name AS accountName,group_name AS groupName,currency,value_text AS valueText,
       server_time AS serverTime,server_zone AS serverZone,assignee,handled_at AS handledAt
""";
  private static final String ORDER = " ORDER BY occurred_at DESC,id DESC";
  private final JdbcTemplate jdbc;
  private final NamedParameterJdbcTemplate named;
  private final JsonValues json;
  private final AuditLog audit;

  public AlertController(
      com.mt5.lex.risk.DataMode mode, JdbcTemplate jdbc, JsonValues json, AuditLog audit) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.named = new NamedParameterJdbcTemplate(jdbc);
    this.json = json;
    this.audit = audit;
  }

  public record Decision(String status, String note, long revision) {}

  @GetMapping("/alerts/rule-names")
  @Transactional(readOnly = true)
  public List<String> ruleNames(
      @RequestParam(required = false) String product,
      @RequestParam(required = false) Long source,
      @RequestParam(required = false) Integer ruleType,
      org.springframework.security.core.Authentication user) {
    var params = new HashMap<String, Object>();
    params.put("mode", mode.name());
    String scope = CompanyVisibility.current().rules();
    if (source != null) {
      scope += " AND source_id=:source";
      params.put("source", source);
    }
    if (ruleType != null) {
      scope += " AND rule_type=:ruleType";
      params.put("ruleType", ruleType);
    }
    String names = "SELECT rule_name AS name FROM alert_console WHERE data_mode=:mode" + scope;
    if (product != null && !product.isBlank()) {
      names += " AND product=:product";
      params.put("product", product);
    }
    if ((product == null || product.isBlank() || "RG".equals(product))
        && user.getAuthorities().stream().anyMatch(a -> a.getAuthority().equals("RULE_READ"))) {
      names +=
          " UNION ALL SELECT name FROM risk_rule WHERE source_id IN"
              + " (SELECT id FROM risk_source WHERE mode=:mode)"
              + scope;
    }
    return named.queryForList(
        "SELECT DISTINCT name FROM ("
            + names
            + ") names WHERE name IS NOT NULL AND name<>''"
            + " ORDER BY name",
        params,
        String.class);
  }

  /** Distinct monitored objects in consecutive 24-hour windows, independent of alert pagination. */
  @GetMapping("/alerts/risk-exceptions")
  public List<Map<String, Object>> riskExceptions() {
    String sql =
        """
SELECT rule_type AS ruleType,
       IF(occurred_at >= UTC_TIMESTAMP() - INTERVAL 1 DAY, 1, 0) AS currentWindow,
       COUNT(DISTINCT source_id, rule_name, COALESCE(symbol,''), COALESCE(trade_account,'')) AS objects
FROM alert_console
WHERE data_mode=:mode AND rule_type IN (5,6,7,12)
  AND occurred_at >= UTC_TIMESTAMP() - INTERVAL 2 DAY AND occurred_at <= UTC_TIMESTAMP()
"""
            + CompanyVisibility.current().rules()
            + " GROUP BY rule_type,currentWindow";
    return named.queryForList(sql, Map.of("mode", mode.name()));
  }

  @GetMapping("/alerts")
  @Transactional(readOnly = true)
  public Map<String, Object> alerts(
      @ModelAttribute AlertFilter filter,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    if (page < 1 || size < 1 || size > 200) throw bad("Invalid alert page");
    var args = new HashMap<String, Object>();
    args.put("mode", mode.name());
    String scope = filter.conditions(args) + CompanyVisibility.current().rules();
    // Queue totals need the display joins only when filtering on a derived column.
    // Both views enforce retention. Company scope and mode remain in the predicate.
    String queueView = Collections.disjoint(args.keySet(),
        Set.of("login", "product", "platform", "ruleName")) ? "retained_risk_alert" : "alert_console";
    var queues = new LinkedHashMap<String, Long>();
    named.query(
        "SELECT status,COUNT(*) AS total FROM " + queueView + scope + " GROUP BY status",
        args,
        (org.springframework.jdbc.core.RowCallbackHandler)
            rs -> {
              queues.put(rs.getString(1), rs.getLong(2));
            });
    long total =
        filter.status() == null || filter.status().isBlank()
            ? queues.values().stream().mapToLong(Long::longValue).sum()
            : queues.getOrDefault(filter.status(), 0L);
    String where = scope + filter.selectedQueue(args);
    args.put("size", size);
    args.put("offset", (long) (page - 1) * size);
    return Map.of(
        "rows",
        named.queryForList(
            COLUMNS + " FROM alert_console" + where + ORDER + " LIMIT :size OFFSET :offset", args),
        "total",
        total,
        "queues",
        queues);
  }

  @GetMapping("/alerts/accounts/{source}/{login}")
  @Transactional(readOnly = true)
  public Map<String, Object> accountHistory(@PathVariable long source, @PathVariable String login) {
    mode.requireSource(source);
    if (!login.matches("[0-9]{1,20}")) throw bad("Invalid account login");
    if (mode.name().equals("DEMO") && CompanyVisibility.current().rules().isEmpty()) {
      var snapshot =
          jdbc.query(
              "SELECT pending_count,recent_alerts FROM demo_account_alert_snapshot WHERE"
                  + " source_id=? AND account_login=?",
              (rs, i) ->
                  Map.<String, Object>of(
                      "rows",
                      json.parse(rs.getString(2)),
                      "queues",
                      Map.of("pending", rs.getInt(1)),
                      "snapshot",
                      true),
              source,
              login);
      if (!snapshot.isEmpty()) return snapshot.get(0);
    }
    return alerts(AlertFilter.account(source, login), 1, 20);
  }

  @GetMapping("/alerts/csv")
  @Transactional(readOnly = true)
  public void export(
      @ModelAttribute AlertFilter filter,
      @RequestParam(defaultValue = "fields") String layout,
      jakarta.servlet.http.HttpServletResponse response) {
    var args = new HashMap<String, Object>();
    args.put("mode", mode.name());
    String where =
        filter.conditions(args) + CompanyVisibility.current().rules() + filter.selectedQueue(args);
    named.query(
        COLUMNS + " FROM alert_console" + where + ORDER,
        args,
        (org.springframework.jdbc.core.ResultSetExtractor<Void>)
            rs -> {
              try {
                if (layout.equals("console")) AlertCsv.write(response, rs);
                else
                  com.mt5.lex.risk.reports.CsvRows.write(
                      response, "alerts-" + mode.name().toLowerCase(Locale.ROOT), rs);
              } catch (java.io.IOException e) {
                throw new java.io.UncheckedIOException(e);
              }
              return null;
            });
  }

  @PostMapping("/alerts/mark-viewed")
  @Transactional
  public Map<String, Integer> markViewed(@ModelAttribute AlertFilter filter, Principal actor) {
    var args = new HashMap<String, Object>();
    args.put("mode", mode.name());
    args.put("actor", actor.getName());
    String scope = filter.conditions(args) + CompanyVisibility.current().rules();
    if (filter.status() != null && !filter.status().isEmpty() && !filter.status().equals("pending"))
      throw bad("Only pending alerts can be marked as viewed");
    int count =
        named.update(
            "UPDATE risk_alert target JOIN (SELECT id FROM alert_console"
                + scope
                + ") selected ON selected.id=target.id SET target.status='viewed',"
                + " target.handled_by=:actor,"
                + " target.revision=target.revision+1,target.decision_at=UTC_TIMESTAMP(6) WHERE"
                + " target.status='pending'",
            args);
    if (count > 0)
      audit.record(actor.getName(), "alert.bulk-viewed", 0L, "批量标记 " + count + " 条待处理告警为已查看");
    return Map.of("updated", count);
  }

  @GetMapping("/alerts/{id}")
  public JsonNode detail(@PathVariable long id) {
    return jdbc
        .query(
            "SELECT detail FROM retained_risk_alert WHERE id=? AND data_mode=?"
                + CompanyVisibility.current().rules(),
            (rs, i) -> json.parse(rs.getString(1)),
            id,
            mode.name())
        .stream()
        .findFirst()
        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
  }

  @PutMapping("/alerts/{id}")
  @Transactional
  public void decide(@PathVariable long id, @RequestBody Decision decision, Principal actor) {
    if (decision.status() == null
        || !AlertFilter.STATUSES.contains(decision.status())
        || decision.note() != null && decision.note().length() > 2000)
      throw bad("Invalid decision");
    RuleController.checkRevision(
        jdbc.update(
            """
UPDATE risk_alert a JOIN retained_risk_alert visible ON visible.id=a.id
SET a.status=?,a.note=?,a.handled_by=?,a.decision_at=UTC_TIMESTAMP(6),a.revision=a.revision+1
WHERE a.id=? AND a.revision=? AND a.data_mode=?
""",
            decision.status(),
            decision.note(),
            actor.getName(),
            id,
            decision.revision(),
            mode.name()));
    String note =
        decision.note() == null || decision.note().isBlank() ? "" : "，备注=" + decision.note().strip();
    audit.record(
        actor.getName(), "alert." + decision.status(), id, "状态=" + decision.status() + note);
  }

  private static ResponseStatusException bad(String message) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
  }
}
