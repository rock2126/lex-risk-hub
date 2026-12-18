package com.mt5.lex.risk.rules;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.*;
import com.mt5.lex.risk.security.CompanyVisibility;
import com.mt5.lex.risk.source.NativeQuoteConfiguration;
import com.mt5.lex.risk.source.NativeQuotes;
import java.security.Principal;
import java.sql.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/rules")
public class RuleController {
  private final com.mt5.lex.risk.DataMode mode;
  private final JdbcTemplate jdbc;
  private final JsonValues json;
  private final AuditLog audit;
  private final NativeQuoteConfiguration quotes;
  private static final String COMPARISON_UNAVAILABLE = "请配置并启用不同的主行情源和参考行情源";

  public RuleController(
      com.mt5.lex.risk.DataMode mode, JdbcTemplate jdbc, JsonValues json, AuditLog audit,
      NativeQuoteConfiguration quotes) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.json = json;
    this.audit = audit;
    this.quotes = quotes;
  }

  @GetMapping("/source-requirements")
  public Map<Integer, String> sourceRequirements(@RequestParam long source) {
    mode.requireSource(source);
    var missing = SourceRequirements.missing(source,
        jdbc.queryForObject("SELECT intake FROM risk_source WHERE id=?", String.class, source));
    if (source != NativeQuotes.SOURCE || missing.containsKey(80) || quotes.comparisonAvailable())
      return missing;
    var result = new LinkedHashMap<>(missing);
    result.put(80, COMPARISON_UNAVAILABLE);
    return result;
  }

  @GetMapping("/schemas")
  public List<JsonNode> schemas() {
    return jdbc.query(
        "SELECT definition FROM rule_schema "
            + ("LIVE".equals(mode.name()) ? "" : "WHERE rule_type<>80 ")
            + "ORDER BY rule_type",
        (rs, i) -> json.parse(rs.getString(1)));
  }

  @GetMapping
  public List<ObjectNode> list(@RequestParam(required = false) Integer type) {
    String sql =
        "SELECT r.*,s.intake,s.name AS source_name,s.active AS source_active"
            + " FROM risk_rule r JOIN risk_source s ON s.id=r.source_id WHERE s.mode=?"
            + CompanyVisibility.current().rules();
    var rules =
        type == null
            ? jdbc.query(sql + " ORDER BY r.id DESC", this::map, mode.name())
            : jdbc.query(sql + " AND rule_type=? ORDER BY r.id DESC", this::map, mode.name(), type);
    var comparisons = rules.stream().filter(r -> r.path("type").asInt() == 80
        && r.path("dataSourceId").asLong() == NativeQuotes.SOURCE).toList();
    if (!comparisons.isEmpty() && !quotes.comparisonAvailable())
      comparisons.forEach(r -> r.put("unavailableReason", COMPARISON_UNAVAILABLE));
    if (rules.stream().anyMatch(r -> r.path("dataSourceId").asLong() == 103)) {
      var byId = new HashMap<Long, ObjectNode>();
      rules.forEach(r -> byId.put(r.path("id").asLong(), r));
      jdbc.query(
          "SELECT rule_id,revision,evaluated_at,coverage FROM rule_scan_coverage",
          rs -> {
            var rule = byId.get(rs.getLong(1));
            if (rule != null && rule.path("revision").asLong() == rs.getLong(2)) {
              var coverage = (ObjectNode) json.parse(rs.getString(4));
              coverage.put("checkedAt", rs.getTimestamp(3).toInstant().toString());
              rule.set("coverage", coverage);
            }
          });
    }
    return rules;
  }

  private ObjectNode map(ResultSet rs, int index) throws SQLException {
    ObjectNode rule = (ObjectNode) json.parse(rs.getString("config"));
    var missing = SourceRequirements.missing(rs.getLong("source_id"), rs.getString("intake"))
        .get(rs.getInt("rule_type"));
    if (missing != null) rule.put("unavailableReason", missing);
    return rule.put("id", rs.getLong("id"))
        .put("revision", rs.getLong("revision"))
        .put("enabled", rs.getBoolean("enabled"))
        .put("type", rs.getInt("rule_type"))
        .put("dataSourceId", rs.getLong("source_id"))
        .put("dataSourceName", rs.getString("source_name"))
        .put("sourceActive", rs.getBoolean("source_active"))
        .put("priority", rs.getString("priority"))
        .put("name", rs.getString("name"));
  }

  @PostMapping
  @Transactional
  public Map<String, Long> create(@RequestBody ObjectNode input, Principal actor) {
    var value = validated(input);
    long id = RuleDefinition.insert(jdbc, value);
    audit.record(actor.getName(), "rule.create", id, describeRule(value));
    return Map.of("id", id, "revision", 1L);
  }

  @PutMapping("/{id}")
  @Transactional
  public void update(
      @PathVariable long id,
      @RequestParam long revision,
      @RequestBody ObjectNode input,
      Principal actor) {
    var value = validated(input);
    var args = new ArrayList<>(Arrays.asList(RuleDefinition.fields(value)));
    args.add(id);
    args.add(revision);
    args.add(mode.name());
    // The editor fixes both identities after creation. Persisted evidence, throttle keys
    // and template ownership must not be moved to another feed or rule type by an API call.
    args.add(value.required("dataSourceId").asLong());
    args.add(value.required("type").asInt());
    int changed =
        jdbc.update(
            """
UPDATE risk_rule SET source_id=?,rule_type=?,name=?,enabled=?,priority=?,config=?,revision=revision+1
WHERE id=? AND revision=? AND source_id IN (SELECT id FROM risk_source WHERE mode=?)
AND source_id=? AND rule_type=?
""",
            args.toArray());
    checkRevision(changed);
    audit.record(actor.getName(), "rule.update", id, describeRule(value));
  }

  @DeleteMapping("/{id}")
  @Transactional
  public void delete(@PathVariable long id, @RequestParam long revision, Principal actor) {
    var existing =
        jdbc.queryForList(
            "SELECT name,rule_type,source_id FROM risk_rule WHERE id=? AND source_id IN (SELECT id"
                + " FROM risk_source WHERE mode=?)",
            id,
            mode.name());
    checkRevision(
        jdbc.update(
            "DELETE FROM risk_rule WHERE id=? AND revision=? AND source_id IN (SELECT id FROM"
                + " risk_source WHERE mode=?)",
            id,
            revision,
            mode.name()));
    String detail =
        existing.isEmpty()
            ? ""
            : "名称="
                + existing.get(0).get("name")
                + "，类型="
                + existing.get(0).get("rule_type")
                + "，数据源="
                + existing.get(0).get("source_id");
    audit.record(actor.getName(), "rule.delete", id, detail);
  }

  private static String describeRule(ObjectNode value) {
    return "名称="
        + value.path("name").asText("")
        + "，数据源="
        + value.path("dataSourceId").asLong()
        + "，类型="
        + value.path("type").asInt()
        + "，状态="
        + (value.path("enabled").asBoolean() ? "启用" : "停用")
        + "，优先级="
        + value.path("priority").asText("")
        + "，参数="
        + value.path("params");
  }

  private ObjectNode validated(ObjectNode input) {
    ObjectNode rule = RuleDefinition.configuration(input);
    var type = rule.path("type");
    var source = rule.path("dataSourceId");
    RuleValidator.require(type.isIntegralNumber() && type.canConvertToInt() && type.intValue() > 0
        && source.isIntegralNumber() && source.canConvertToLong() && source.longValue() > 0,
        "Invalid rule type or data source");
    var schemas =
        jdbc.queryForList(
            "SELECT definition FROM rule_schema WHERE rule_type=?",
            String.class,
            rule.path("type").asInt());
    mode.requireSource(rule.path("dataSourceId").asLong());
    var sources =
        jdbc.queryForList(
            "SELECT platform FROM risk_source WHERE id=? AND active=TRUE FOR SHARE",
            String.class,
            rule.path("dataSourceId").asLong());
    RuleValidator.require(
        !schemas.isEmpty() && !sources.isEmpty(), "Unknown rule type or data source");
    RuleValidator.validate(rule, json.parse(schemas.get(0)), sources.get(0));
    String requirement =
        sourceRequirements(rule.path("dataSourceId").asLong())
            .get(rule.path("type").asInt());
    if (rule.path("enabled").asBoolean() && requirement != null)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, requirement);
    return rule;
  }

  public static void checkRevision(int changed) {
    if (changed != 1)
      throw new ResponseStatusException(
          HttpStatus.CONFLICT, "Record changed or was removed. Refresh and retry.");
  }
}
