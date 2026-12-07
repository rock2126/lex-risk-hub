package com.mt5.lex.risk.rules;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.sql.Statement;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;

final class RuleDefinition {
  private RuleDefinition() {}

  static ObjectNode configuration(ObjectNode input) {
    ObjectNode rule = input.deepCopy();
    rule.retain(
        "type",
        "dataSourceId",
        "name",
        "enabled",
        "priority",
        "params",
        "scopeLogins",
        "scopeGroups",
        "scopeSymbols",
        "scopeCurrencies",
        "reportIntervalSec",
        "maxRemindCount",
        "resetOnValueChange");
    return rule;
  }

  static long insert(JdbcTemplate jdbc, ObjectNode value) {
    var key = new GeneratedKeyHolder();
    jdbc.update(
        connection -> {
          var statement =
              connection.prepareStatement(
                  """
INSERT INTO risk_rule(source_id,rule_type,name,enabled,priority,config) VALUES(?,?,?,?,?,?)
""",
                  Statement.RETURN_GENERATED_KEYS);
          Object[] fields = fields(value);
          for (int i = 0; i < fields.length; i++) statement.setObject(i + 1, fields[i]);
          return statement;
        },
        key);
    return Objects.requireNonNull(key.getKey()).longValue();
  }

  static Object[] fields(ObjectNode value) {
    return new Object[] {
      value.get("dataSourceId").asLong(),
      value.get("type").asInt(),
      value.get("name").asText(),
      value.get("enabled").booleanValue(),
      value.get("priority").asText(),
      value.toString()
    };
  }
}
