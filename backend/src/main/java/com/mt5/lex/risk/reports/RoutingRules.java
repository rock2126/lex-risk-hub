package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.math.BigDecimal;
import java.security.Principal;
import java.time.Instant;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/routing-rules")
@Transactional
public class RoutingRules {
  @JsonIgnoreProperties(ignoreUnknown = true)
  public record Definition(
      @NotNull Integer priority,
      @Size(max = 150) String server,
      @Positive Long login,
      @Size(max = 150) String groupPattern,
      @Size(max = 150) String securityPattern,
      @Size(max = 150) String symbolPattern,
      @NotNull @DecimalMin("0") @DecimalMax("1") BigDecimal fractionA,
      @Size(max = 160) String profileLabel,
      @NotNull Boolean enabled,
      @Size(max = 1000) String note) {}

  public record Version(
      long id,
      long revision,
      Definition rule,
      boolean deleted,
      String actor,
      Instant effectiveAt) {}

  public record Match(
      Long matchedRuleId,
      BigDecimal fraction,
      boolean viaDefault,
      String securityResolved,
      String coreSymbol) {}

  private static final String SELECT =
      """
      SELECT r.id,v.revision,v.definition,v.deleted,v.actor,v.effective_at FROM routing_rule r
      JOIN routing_rule_version v ON v.rule_id=r.id
      """;
  private final JdbcTemplate jdbc;
  private final ObjectMapper mapper;
  private final DataMode mode;
  private final AuditLog audit;

  public RoutingRules(JdbcTemplate jdbc, ObjectMapper mapper, DataMode mode, AuditLog audit) {
    this.jdbc = jdbc;
    this.mapper = mapper;
    this.mode = mode;
    this.audit = audit;
  }

  @GetMapping
  @Transactional(readOnly = true)
  public List<Version> list() {
    return versions(
        SELECT
            + " WHERE r.data_mode=? AND v.revision=r.revision AND r.deleted=FALSE ORDER BY"
            + " CAST(v.definition->>'$.priority' AS SIGNED),r.id",
        mode.name());
  }

  @Transactional(readOnly = true)
  public List<Version> timeline() {
    return versions(
        SELECT + " WHERE r.data_mode=? ORDER BY v.effective_at,r.id,v.revision", mode.name());
  }

  public static List<Version> turnoverRulesAt(List<Version> timeline, Instant cutoff) {
    var latest = new HashMap<Long, Version>();
    for (var version : timeline) {
      if (!version.effectiveAt().isBefore(cutoff)) break;
      latest.put(version.id(), version);
    }
    return latest.values().stream()
        .filter(v -> !v.deleted() && v.rule().login() == null)
        .sorted(
            Comparator.comparingInt((Version v) -> v.rule().priority())
                .thenComparingLong(Version::id))
        .toList();
  }

  @GetMapping("/{id}/history")
  @Transactional(readOnly = true)
  public List<Version> history(@PathVariable long id) {
    var result =
        versions(
            SELECT + " WHERE r.data_mode=? AND r.id=? ORDER BY v.revision DESC", mode.name(), id);
    if (result.isEmpty()) throw missing();
    return result;
  }

  private List<Version> versions(String sql, Object... args) {
    return jdbc.query(
        sql,
        (rs, i) -> {
          try {
            return new Version(
                rs.getLong(1),
                rs.getLong(2),
                mapper.readValue(rs.getString(3), Definition.class),
                rs.getBoolean(4),
                rs.getString(5),
                rs.getTimestamp(6).toInstant());
          } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            throw new IllegalStateException("Invalid stored routing rule", e);
          }
        },
        args);
  }

  @PostMapping
  public long create(@RequestBody @Valid Definition rule, Principal actor) {
    jdbc.update("INSERT INTO routing_rule(data_mode) VALUES(?)", mode.name());
    long id = Objects.requireNonNull(jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class));
    save(id, 1, rule, false, actor);
    return id;
  }

  @PutMapping("/{id}")
  public void update(
      @PathVariable long id,
      @RequestParam long revision,
      @RequestBody @Valid Definition rule,
      Principal actor) {
    advance(id, revision, false);
    save(id, revision + 1, rule, false, actor);
  }

  @DeleteMapping("/{id}")
  public void delete(@PathVariable long id, @RequestParam long revision, Principal actor) {
    var previous = history(id).get(0);
    advance(id, revision, true);
    save(id, revision + 1, previous.rule, true, actor);
  }

  private void advance(long id, long revision, boolean deleted) {
    if (jdbc.update(
            "UPDATE routing_rule SET revision=revision+1,deleted=? WHERE data_mode=? AND id=? AND"
                + " revision=? AND deleted=FALSE",
            deleted,
            mode.name(),
            id,
            revision)
        == 1) return;
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM routing_rule WHERE data_mode=? AND id=?",
            Integer.class,
            mode.name(),
            id)
        == 0) throw missing();
    throw new ResponseStatusException(HttpStatus.CONFLICT, "Routing rule changed");
  }

  private ResponseStatusException missing() {
    return new ResponseStatusException(HttpStatus.NOT_FOUND);
  }

  private void save(long id, long revision, Definition rule, boolean deleted, Principal actor) {
    jdbc.update(
        "INSERT INTO routing_rule_version(rule_id,revision,definition,deleted,actor)"
            + " VALUES(?,?,?,?,?)",
        id,
        revision,
        mapper.valueToTree(rule).toString(),
        deleted,
        actor.getName());
    audit.record(
        actor.getName(),
        deleted ? "routing.delete" : revision == 1 ? "routing.create" : "routing.update",
        id,
        "A-Book 比例="
            + rule.fractionA().multiply(BigDecimal.valueOf(100)).stripTrailingZeros().toPlainString()
            + "%，优先级="
            + rule.priority()
            + "，启用="
            + (Boolean.TRUE.equals(rule.enabled()) ? "是" : "否"));
  }

  @GetMapping("/preview")
  @Transactional(readOnly = true)
  public Match preview(
      @RequestParam(defaultValue = "") String server,
      @RequestParam(required = false) Long login,
      @RequestParam(defaultValue = "") String group,
      @RequestParam(defaultValue = "") String security,
      @RequestParam(defaultValue = "") String symbol) {
    return resolve(list(), server, login, group, security, symbol);
  }

  public static Match resolve(
      List<Version> rules,
      String server,
      Long login,
      String group,
      String security,
      String symbol) {
    String core = symbol.strip().toUpperCase(Locale.ROOT).split("[.#]", 2)[0];
    if (security.isBlank()) {
      security =
          switch (ReportSymbol.category(core)) {
            case "Metal" -> "Metals";
            case "Index" -> "Indices";
            case "Crypto" -> "Crypto";
            case "Energy" -> "Energies";
            case "Stock" -> "Stocks";
            default -> "Forex";
          };
    }
    for (var version : rules) {
      var r = version.rule;
      if (r.enabled
          && (r.server == null || r.server.isBlank() || r.server.equalsIgnoreCase(server))
          && (r.login == null || r.login.equals(login))
          && match(r.groupPattern, group)
          && match(r.securityPattern, security)
          && match(r.symbolPattern, core))
        return new Match(version.id, r.fractionA, false, security, core);
    }
    return new Match(null, BigDecimal.ZERO, true, security, core);
  }

  /** A literal backslash separates MT5 group components. Only * and ? are wildcards. */
  private static boolean match(String pattern, String value) {
    if (pattern == null || pattern.isBlank()) return true;
    String mask = pattern.strip().toLowerCase(Locale.ROOT);
    String text = value.toLowerCase(Locale.ROOT);
    int p = 0, v = 0, lastStar = -1, nextTry = 0;
    while (v < text.length()) {
      if (p < mask.length() && mask.charAt(p) == '*') {
        lastStar = p++;
        nextTry = v;
      } else if (p < mask.length() && (mask.charAt(p) == '?' || mask.charAt(p) == text.charAt(v))) {
        p++;
        v++;
      } else if (lastStar >= 0) {
        p = lastStar + 1;
        v = ++nextTry;
      } else return false;
    }
    while (p < mask.length() && mask.charAt(p) == '*') p++;
    return p == mask.length();
  }
}
