package com.mt5.lex.risk.rules;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.source.SourceAdapter;
import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Provision the operator's original rule configurations once per managed trading feed. */
@Service
public class LiveRuleTemplates {
  private final JdbcTemplate jdbc;
  private final JsonValues json;
  private final List<SourceAdapter> feeds;

  public LiveRuleTemplates(JdbcTemplate jdbc, JsonValues json, List<SourceAdapter> feeds) {
    this.jdbc = jdbc;
    this.json = json;
    this.feeds = feeds;
  }

  @Transactional
  public void provision() {
    // Source edits take the registry guard before the source row. Match that order even
    // when a poller provisions a new connection concurrently with an operator's change.
    jdbc.queryForObject(
        "SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
    boolean hasTradingFeed = false;
    for (var feed : feeds) {
      long source = feed.sourceId();
      if (!feed.configured()) continue;
      var platforms =
          jdbc.queryForList(
              "SELECT platform FROM risk_source WHERE id=? AND mode='LIVE' AND active FOR UPDATE",
              String.class,
              source);
      if (platforms.isEmpty()) continue;
      hasTradingFeed = true;
      if (source == 103) upgradeSnapshotTemplates();
      if (Boolean.TRUE.equals(
          jdbc.queryForObject(
              "SELECT EXISTS(SELECT 1 FROM live_rule_template WHERE source_id=?)",
              Boolean.class,
              source))) continue;
      var templates =
          jdbc.query(
              """
              SELECT r.id,r.revision,r.enabled,r.config,s.definition
              FROM risk_rule r JOIN risk_source d ON d.id=r.source_id
              JOIN rule_schema s ON s.rule_type=r.rule_type
              WHERE d.mode='DEMO'
              ORDER BY r.id
              """,
              (rs, i) ->
                  new Template(
                      rs.getLong(1),
                      rs.getLong(2),
                      rs.getBoolean(3),
                      (ObjectNode) json.parse(rs.getString(4)),
                      json.parse(rs.getString(5))));
      for (var template : templates) install(source, platforms.get(0), template);
    }
    if (hasTradingFeed) provisionRouting();
  }

  @Transactional
  public void provisionNative(long source, String server, boolean reference, boolean compare) {
    String name = "MT5 Quotes · " + server;
    if (name.length() > 120) name = server;
    jdbc.update(
        "INSERT IGNORE INTO risk_source(id,name,platform,mode,intake)"
            + " VALUES(?,?,'MT5','LIVE','mt5-quotes')",
        source,
        name);
    var identity =
        jdbc.queryForObject(
            "SELECT intake FROM risk_source WHERE id=? AND mode='LIVE' AND platform='MT5' FOR UPDATE",
            String.class,
            source);
    if (!"mt5-quotes".equals(identity)) throw new IllegalStateException("Quote source identity mismatch");
    if (reference) return;
    for (int type : compare ? List.of(6, 11, 80) : List.of(6, 11)) {
      if (Boolean.TRUE.equals(
          jdbc.queryForObject(
              "SELECT EXISTS(SELECT 1 FROM live_rule_template WHERE source_id=? AND"
                  + " template_id=?)",
              Boolean.class,
              source,
              type))) continue;
      var schema =
          json.parse(
              jdbc.queryForObject(
                  "SELECT definition FROM rule_schema WHERE rule_type=?", String.class, type));
      var rule =
          tools.jackson.databind.node.JsonNodeFactory.instance
              .objectNode()
              .put("type", type)
              .put("dataSourceId", source)
              .put("name", schema.path("nameZh").asText())
              .put("priority", "high")
              .put("enabled", true)
              .put("reportIntervalSec", 60)
              .put("maxRemindCount", 0)
              .put("resetOnValueChange", true);
      rule.putObject("params");
      RuleValidator.validate(rule, schema, "MT5");
      long id = RuleDefinition.insert(jdbc, rule);
      jdbc.update(
          "INSERT INTO live_rule_template(source_id,template_id,template_revision,rule_id)"
              + " VALUES(?,?,1,?)",
          source,
          type,
          id);
      jdbc.update(
          "INSERT INTO risk_audit(actor,action,entity_id,data_mode)"
              + " VALUES('system','rule.from_template',?,'LIVE')",
          id);
    }
  }

  // Only restore originally provisioned, untouched rules. Clearing the old capability
  // marker makes this upgrade idempotent and preserves subsequent operator edits.
  private void upgradeSnapshotTemplates() {
    var ids =
        jdbc.queryForList(
            """
SELECT live.id FROM live_rule_template t
JOIN risk_rule live ON live.id=t.rule_id AND live.source_id=t.source_id
LEFT JOIN risk_rule demo ON demo.id=t.template_id
WHERE t.source_id=103 AND t.disabled_reason IS NOT NULL
  AND live.rule_type IN (66,69,74,79) AND live.revision=1 AND NOT live.enabled AND (demo.id IS NULL OR demo.enabled)
FOR UPDATE
""",
            Long.class);
    for (long id : ids) {
      jdbc.update(
          "UPDATE risk_rule SET enabled=TRUE,config=JSON_SET(config,'$.enabled',TRUE),"
              + "revision=revision+1 WHERE id=?",
          id);
      jdbc.update(
          "INSERT INTO risk_audit(actor,action,entity_id,data_mode)"
              + " VALUES('system','rule.enable',?,'LIVE')",
          id);
    }
    jdbc.update(
        """
        UPDATE live_rule_template t JOIN risk_rule r ON r.id=t.rule_id AND r.source_id=t.source_id
        SET t.disabled_reason=NULL WHERE t.source_id=103 AND t.disabled_reason IS NOT NULL
        AND r.rule_type IN (66,69,74,79)
        """);
  }

  private void provisionRouting() {
    if (Boolean.TRUE.equals(
        jdbc.queryForObject(
            "SELECT EXISTS(SELECT 1 FROM routing_rule WHERE data_mode='LIVE' AND prototype_id IS"
                + " NOT NULL)",
            Boolean.class))) return;
    jdbc.update(
        """
        INSERT INTO routing_rule(data_mode,prototype_id)
        SELECT 'LIVE',id FROM routing_rule WHERE data_mode='DEMO' AND NOT deleted ORDER BY id
        """);
    jdbc.update(
        """
INSERT INTO routing_rule_version(rule_id,revision,definition,deleted,actor)
SELECT live.id,1,v.definition,FALSE,'system'
FROM routing_rule live JOIN routing_rule demo ON demo.id=live.prototype_id AND demo.data_mode='DEMO'
JOIN routing_rule_version v ON v.rule_id=demo.id AND v.revision=demo.revision
WHERE live.data_mode='LIVE'
""");
  }

  private record Template(
      long id, long revision, boolean enabled, ObjectNode config, JsonNode schema) {}

  private void install(long source, String platform, Template template) {
    var rule = RuleDefinition.configuration(template.config());
    int type = rule.required("type").intValue();
    String reason = SourceRequirements.missing(source).get(type);
    Long ruleId = null;
    if (platform.equals("MT5")
        || !template.schema().path("slug").asText().equals("slippage-asymmetry")) {
      rule.put("dataSourceId", source).put("enabled", template.enabled() && reason == null);
      RuleValidator.validate(rule, template.schema(), platform);
      ruleId = RuleDefinition.insert(jdbc, rule);
    } else {
      reason = "This rule requires MT5";
    }
    jdbc.update(
        "INSERT INTO"
            + " live_rule_template(source_id,template_id,template_revision,rule_id,disabled_reason)"
            + " VALUES(?,?,?,?,?)",
        source,
        template.id(),
        template.revision(),
        ruleId,
        reason);
    if (ruleId != null)
      jdbc.update(
          "INSERT INTO risk_audit(actor,action,entity_id,data_mode)"
              + " VALUES('system','rule.from_demo',?,'LIVE')",
          ruleId);
  }
}
