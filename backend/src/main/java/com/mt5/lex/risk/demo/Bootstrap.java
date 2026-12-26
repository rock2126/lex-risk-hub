package com.mt5.lex.risk.demo;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.rules.LiveRuleTemplates;
import java.io.InputStream;
import java.nio.file.Path;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public record Bootstrap(
    JdbcTemplate jdbc,
    ObjectMapper mapper,
    DemoImporter importer,
    Environment env,
    LiveRuleTemplates liveRules)
    implements ApplicationRunner {
  @Override
  public void run(ApplicationArguments arguments) throws Exception {
    try (InputStream in = Bootstrap.class.getResourceAsStream("/rule-schemas.json")) {
      for (JsonNode schema : mapper.readTree(in)) {
        jdbc.update(
            "INSERT INTO rule_schema(rule_type,definition) VALUES(?,?) ON DUPLICATE KEY UPDATE"
                + " definition=?",
            schema.required("type").intValue(),
            schema.toString(),
            schema.toString());
      }
    }
    String fixture = env.getProperty("risk.runtime.demo-file");
    if (fixture != null && !fixture.isBlank()) {
      Path seed = Path.of(fixture);
      importer.load(seed);
      importer.seedLiveSymbolCategories();
      importer.seedLiquidityAccounts();
      Path scopes = seed.resolveSibling("demo-scopes.ndjson.gz");
      if (java.nio.file.Files.isRegularFile(scopes)) importer.refreshScopes(scopes);
      Path details = seed.resolveSibling("demo-details.ndjson.gz");
      if (java.nio.file.Files.isRegularFile(details)) importer.refreshDetails(details);
      Path accounts = seed.resolveSibling("demo-account-alerts.ndjson.gz");
      if (java.nio.file.Files.isRegularFile(accounts)) importer.refreshAccountAlerts(accounts);
      liveRules.provision();
    }
    importer.projectTrades();
  }
}
