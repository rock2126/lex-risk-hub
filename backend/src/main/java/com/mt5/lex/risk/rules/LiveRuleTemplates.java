package com.mt5.lex.risk.rules;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.source.SourceAdapter;
import com.mt5.lex.risk.source.VtsTradingReader;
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
  private final VtsTradingReader vts;

  public LiveRuleTemplates(
      JdbcTemplate jdbc, JsonValues json, List<SourceAdapter> feeds, VtsTradingReader vts) {
    this.jdbc = jdbc;
    this.json = json;
    this.feeds = feeds;
    this.vts = vts;
  }

  @Transactional
  public void provision() {
    boolean hasTradingFeed = false;
    for (var feed : feeds) {
      long source = feed.sourceId();
      if (!feed.configured() || source == 102 && !vts.configured()) continue;
      var platforms =
          jdbc.queryForList(
              "SELECT platform FROM risk_source WHERE id=? AND mode='LIVE' AND active FOR UPDATE",
              String.class,
              source);
      if (platforms.isEmpty()) continue;
      hasTradingFeed = true;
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

  private void provisionRouting() {
    jdbc.queryForObject(
        "SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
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
