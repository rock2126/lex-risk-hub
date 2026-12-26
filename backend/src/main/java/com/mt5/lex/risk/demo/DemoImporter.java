package com.mt5.lex.risk.demo;

import static com.mt5.lex.risk.JsonValues.text;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import java.util.zip.GZIPInputStream;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class DemoImporter {
  private static final String INSERT_ROW =
      """
INSERT INTO report_row(dataset,section_name,server_name,account_login,symbol,group_name,event_day,payload)
VALUES(?,?,?,?,?,?,?,?)
""";
  private final JdbcTemplate jdbc;
  private final ObjectMapper mapper;

  public DemoImporter(JdbcTemplate jdbc, ObjectMapper mapper) {
    this.jdbc = jdbc;
    this.mapper = mapper;
  }

  @Transactional(rollbackFor = Exception.class)
  public void load(Path fixture) throws Exception {
    String hash = digest(fixture);
    String previous = lockImport("prototype");
    if (hash.equals(previous)) {
      if (!hash.equals(lockImport("alert-display"))) restoreAlertFields(fixture, hash);
      return;
    }
    if (!previous.isEmpty())
      throw new IllegalStateException("This database already contains a different demo import");

    List<Object[]> batch = new ArrayList<>(500);
    try (var reader =
        new BufferedReader(
            new InputStreamReader(
                new GZIPInputStream(Files.newInputStream(fixture)), StandardCharsets.UTF_8))) {
      String line;
      while ((line = reader.readLine()) != null) {
        JsonNode record = readCapture(line);
        JsonNode value = record.required(1);
        String kind = record.required(0).asText();
        if (retiredSourceRecord(kind, value)) continue;
        switch (kind) {
          case "row" -> batch.add(reportRow(value));
          case "schema" -> {
            /* The application owns the versioned rule definitions. */
          }
          case "source" ->
              jdbc.update(
                  "INSERT INTO risk_source(id,name,platform,mode) VALUES(?,?,?,'DEMO')",
                  value.required("id").longValue(),
                  text(value, "name"),
                  text(value, "platform"));
          case "rule" -> insertRule(value);
          case "alert" -> insertAlert(value);
          case "setting" ->
              jdbc.update(
                  "INSERT INTO risk_setting(kind,config) VALUES(?,?)",
                  text(value, "kind"),
                  value.required("config").toString());
          case "section" ->
              jdbc.update(
                  "INSERT INTO report_section(dataset,section_name,fields) VALUES(?,?,?)",
                  text(value, "dataset"),
                  text(value, "section"),
                  value.required("fields").toString());
          default -> throw new IOException("Unrecognized demo record");
        }
        if (batch.size() == 500) flush(batch);
      }
    }
    flush(batch);
    jdbc.update("UPDATE demo_import SET sha256=? WHERE dataset='prototype'", hash);
    lockImport("alert-display");
    markAlertFieldsImported(hash);
  }

  // The source view defines decimal precision and NULL semantics. Project once per immutable
  // import, including upgrades of existing databases. Rows and generation commit together.
  @Transactional
  public void projectTrades() {
    var versions = jdbc.queryForList(
        "SELECT sha256 FROM demo_import WHERE dataset='prototype' FOR UPDATE", String.class);
    if (versions.isEmpty() || versions.get(0).isBlank()) return;
    String digest = versions.get(0);
    if (digest.equals(lockImport("trade-view-v1"))) return;
    jdbc.update("DELETE FROM demo_trade_projection");
    jdbc.update("INSERT INTO demo_trade_projection SELECT * FROM demo_trade");
    jdbc.update("UPDATE demo_import SET sha256=? WHERE dataset='trade-view-v1'", digest);
  }

  // Older externally mounted captures can still contain the retired TEST DEMO source.
  private static boolean retiredSourceRecord(String kind, JsonNode value) {
    return switch (kind) {
      case "source" -> value.path("id").asLong() == 1;
      case "rule", "alert" -> value.path("dataSourceId").asLong() == 1;
      case "row", "section" ->
          ("products".equals(text(value, "dataset")) && "1".equals(text(value, "section")))
              || value.path("row").path("dataSourceId").asLong() == 1;
      default -> false;
    };
  }

  /**
   * Bootstrap the Live mappings once. Later edits and intentionally empty workspaces are
   * authoritative.
   */
  @Transactional
  public void seedLiveSymbolCategories() {
    String marker = "live-symbol-categories";
    if (!lockImport(marker).isEmpty()) return;
    boolean configured =
        Boolean.TRUE.equals(
            jdbc.queryForObject(
                """
SELECT EXISTS(SELECT 1 FROM risk_setting WHERE data_mode='LIVE' AND kind='category')
    OR EXISTS(SELECT 1 FROM risk_audit WHERE data_mode='LIVE'
        AND action IN ('category.create','category.update','category.delete'))
""",
                Boolean.class));
    if (!configured) {
      jdbc.update(
          """
INSERT INTO risk_setting(kind,config,data_mode,changed_at)
SELECT 'category',JSON_OBJECT('pattern',config->>'$.pattern','category',config->>'$.category',
       'priority',CAST(config->>'$.priority' AS SIGNED)), 'LIVE',UTC_TIMESTAMP(6)
FROM risk_setting WHERE data_mode='DEMO' AND kind='category' ORDER BY id
""");
    }
    jdbc.update(
        "UPDATE demo_import SET sha256=SHA2('v1',256),imported_at=UTC_TIMESTAMP() WHERE dataset=?",
        marker);
  }

  private void markAlertFieldsImported(String hash) {
    jdbc.update("UPDATE demo_import SET sha256=? WHERE dataset='alert-display'", hash);
  }

  private String alertFields(JsonNode row) {
    var fields = mapper.createObjectNode();
    for (String key :
        List.of(
            "product",
            "dataSourceName",
            "platform",
            "ruleTypeName",
            "ruleName",
            "tradeAccount",
            "accountName",
            "groupName",
            "currency",
            "valueText",
            "serverTime",
            "tzLabel",
            "assignee",
            "handledAt")) {
      if (row.hasNonNull(key)) fields.set(key, row.get(key));
    }
    return fields.toString();
  }

  /** Older imports already contain editable decisions. Only restore missing source metadata. */
  private void restoreAlertFields(Path fixture, String hash) throws IOException {
    String sql =
        "UPDATE risk_alert SET source_fields=? WHERE id=? AND data_mode='DEMO' AND source_fields IS"
            + " NULL";
    List<Object[]> rows = new ArrayList<>();
    try (var reader =
        new BufferedReader(
            new InputStreamReader(
                new GZIPInputStream(Files.newInputStream(fixture)), StandardCharsets.UTF_8))) {
      String line;
      while ((line = reader.readLine()) != null) {
        var record = readCapture(line);
        if (!record.required(0).asText().equals("alert")) continue;
        var row = record.required(1);
        rows.add(new Object[] {alertFields(row), row.required("id").longValue()});
        if (rows.size() == 500) {
          jdbc.batchUpdate(sql, rows);
          rows.clear();
        }
      }
    }
    if (!rows.isEmpty()) jdbc.batchUpdate(sql, rows);
    markAlertFieldsImported(hash);
  }

  @Transactional
  public void seedLiquidityAccounts() {
    jdbc.update(
        """
INSERT INTO liquidity_account(data_mode,demo_id,label,beginning,net_deposit,manual_current,snapshot_equity,margin_util_pct,builtin)
SELECT 'DEMO',payload->>'$.id',payload->>'$.label',payload->>'$.beginning',payload->>'$.netDeposit',
  NULLIF(payload->>'$.manualCurrent','null'),NULLIF(payload->>'$.liveEquity','null'),NULLIF(payload->>'$.marginUtilPct','null'),
  payload->>'$.builtin'='true'
FROM report_row WHERE dataset='hub-risk' AND section_name='lp-breakdown' ORDER BY id
ON DUPLICATE KEY UPDATE demo_id=liquidity_account.demo_id
""");
  }

  /** Keep the archived fixture digest and the broker identities distinct on every import path. */
  private JsonNode readCapture(String line) throws IOException {
    return mapper.readTree(
        line.replace("MT4-Live-01", "MT5-Live-02").replace("MT4", "MT5").replace("mt4", "mt5"));
  }

  private static String digest(Path fixture) throws IOException, NoSuchAlgorithmException {
    var digest = MessageDigest.getInstance("SHA-256");
    try (var input = new DigestInputStream(Files.newInputStream(fixture), digest)) {
      input.transferTo(OutputStream.nullOutputStream());
    }
    String hash = HexFormat.of().formatHex(digest.digest());
    // Both archived fixture revisions produce the same rows after excluding TEST DEMO.
    return switch (hash) {
      case "34e663a8dfff7db3efd06041863f9e35a9fa9f7ceb4c35ec18de803f3b215d64" ->
          "6af83abe4e49c018ebc7d4ac6f4a74d7fcb91d13fac4844bf4da2d3e17363eb3";
      case "0dbd2c65f6305272d3de6c5affd8a0be16d8bacbabcf7852996241b35a7af95a" ->
          "1a3efd5e470f813057a4997f7461e289a6bd81c32e1f177c6e59c96b3436cc62";
      default -> hash;
    };
  }

  private String lockImport(String dataset) {
    jdbc.update(
        "INSERT INTO demo_import(dataset,sha256) VALUES(?,'') ON DUPLICATE KEY UPDATE"
            + " dataset=dataset",
        dataset);
    return jdbc.queryForObject(
        "SELECT sha256 FROM demo_import WHERE dataset=? FOR UPDATE", String.class, dataset);
  }

  /**
   * Only replace derived, read-only report rows. User edits, trading sources and alerts are
   * independent.
   */
  @Transactional(rollbackFor = Exception.class)
  public void refreshScopes(Path fixture) throws Exception {
    String hash = digest(fixture);
    if (hash.equals(lockImport("report-scopes"))) return;
    var sections =
        Map.of(
            "totals-scoped",
            "hub-risk",
            "exposure-scoped",
            "hub-risk",
            "history-scoped",
            "hub-risk",
            "currency-scoped",
            "hub-currency",
            "daily-scoped",
            "hub-daily");
    var fields = new HashMap<String, Set<String>>();
    for (var item : sections.entrySet()) {
      jdbc.update(
          "DELETE FROM report_row WHERE dataset=? AND section_name=?",
          item.getValue(),
          item.getKey());
    }
    var batch = new ArrayList<Object[]>();
    try (var input =
        new BufferedReader(
            new InputStreamReader(
                new GZIPInputStream(Files.newInputStream(fixture)), StandardCharsets.UTF_8))) {
      String line;
      while ((line = input.readLine()) != null) {
        var entry = readCapture(line);
        String section = entry.required("section").asText();
        if (!entry.required("dataset").asText().equals(sections.get(section)))
          throw new IOException("Unexpected report scope");
        JsonNode row = entry.required("row");
        if (!row.path("scopeKey").isTextual()) throw new IOException("Missing scope identity");
        row.propertyNames()
            .forEach(fields.computeIfAbsent(section, k -> new LinkedHashSet<>())::add);
        batch.add(reportRow(entry));
        if (batch.size() == 500) flush(batch);
      }
    }
    if (!fields
        .keySet()
        .containsAll(Set.of("totals-scoped", "history-scoped", "currency-scoped", "daily-scoped")))
      throw new IOException("Incomplete report scope package");
    flush(batch);
    for (var item : fields.entrySet()) {
      String section = item.getKey();
      String columns = mapper.writeValueAsString(item.getValue());
      jdbc.update(
          "INSERT INTO report_section(dataset,section_name,fields) VALUES(?,?,?)"
              + " ON DUPLICATE KEY UPDATE fields=?",
          sections.get(section),
          section,
          columns,
          columns);
    }
    jdbc.update(
        "UPDATE demo_import SET sha256=?,imported_at=CURRENT_TIMESTAMP WHERE"
            + " dataset='report-scopes'",
        hash);
  }

  @Transactional(rollbackFor = Exception.class)
  public void refreshDetails(Path fixture) throws Exception {
    String hash = digest(fixture);
    if (hash.equals(lockImport("report-details"))) {
      seedRoutingRules();
      return;
    }
    jdbc.update("DELETE FROM demo_report_detail");
    var batch = new ArrayList<Object[]>();
    String sql =
        "INSERT INTO demo_report_detail(dataset,section_name,subject,query_params,payload)"
            + " VALUES(?,?,?,?,?)";
    try (var in =
        new BufferedReader(
            new InputStreamReader(
                new GZIPInputStream(Files.newInputStream(fixture)), StandardCharsets.UTF_8))) {
      String line;
      while ((line = in.readLine()) != null) {
        var row = readCapture(line);
        batch.add(
            new Object[] {
              row.required("dataset").asText(),
              row.required("section").asText(),
              row.required("subject").asText(),
              row.required("query").toString(),
              row.required("data").toString()
            });
        if (batch.size() == 100) {
          jdbc.batchUpdate(sql, batch);
          batch.clear();
        }
      }
    }
    if (!batch.isEmpty()) jdbc.batchUpdate(sql, batch);
    seedRoutingRules();
    jdbc.update(
        "UPDATE demo_import SET sha256=?,imported_at=CURRENT_TIMESTAMP WHERE"
            + " dataset='report-details'",
        hash);
  }

  @Transactional(rollbackFor = Exception.class)
  public void refreshAccountAlerts(Path fixture) throws Exception {
    String hash = digest(fixture);
    if (hash.equals(lockImport("account-alerts"))) return;
    var batch = new ArrayList<Object[]>();
    try (var reader =
        new BufferedReader(
            new InputStreamReader(
                new GZIPInputStream(Files.newInputStream(fixture)), StandardCharsets.UTF_8))) {
      String line;
      while ((line = reader.readLine()) != null) {
        var account = readCapture(line);
        if (account.path("source").asLong() == 1) continue;
        batch.add(
            new Object[] {
              account.required("source").longValue(),
              account.required("login").asText(),
              account.required("pending").intValue(),
              account.required("rows").toString()
            });
      }
    }
    jdbc.update("DELETE FROM demo_account_alert_snapshot");
    jdbc.batchUpdate(
        "INSERT INTO demo_account_alert_snapshot"
            + "(source_id,account_login,pending_count,recent_alerts) VALUES(?,?,?,?)",
        batch);
    jdbc.update(
        "UPDATE demo_import SET sha256=?,imported_at=CURRENT_TIMESTAMP WHERE"
            + " dataset='account-alerts'",
        hash);
  }

  private void seedRoutingRules() {
    // The import lock serializes startup. Preserve each rule's local revision after the first seed.
    jdbc.update(
        """
INSERT INTO routing_rule(data_mode,prototype_id)
SELECT 'DEMO',seed.id FROM demo_report_detail d
CROSS JOIN JSON_TABLE(d.payload,'$.rules[*]' COLUMNS(id BIGINT PATH '$.id')) seed
WHERE d.dataset='hub-abadmin' AND d.section_name='stp-rules'
  AND NOT EXISTS (SELECT 1 FROM routing_rule r WHERE r.data_mode='DEMO' AND r.prototype_id=seed.id)
""");
    jdbc.update(
        """
        INSERT INTO routing_rule_version(rule_id,revision,definition,actor)
        SELECT r.id,1,JSON_EXTRACT(d.payload,CONCAT('$.rules[',seed.ord-1,']')),'demo-import'
        FROM demo_report_detail d CROSS JOIN JSON_TABLE(d.payload,'$.rules[*]'
          COLUMNS(ord FOR ORDINALITY,id BIGINT PATH '$.id')) seed
        JOIN routing_rule r ON r.data_mode='DEMO' AND r.prototype_id=seed.id
        WHERE d.dataset='hub-abadmin' AND d.section_name='stp-rules'
          AND NOT EXISTS (SELECT 1 FROM routing_rule_version v WHERE v.rule_id=r.id)
        """);
  }

  private void flush(List<Object[]> batch) {
    if (batch.isEmpty()) return;
    jdbc.batchUpdate(INSERT_ROW, batch);
    batch.clear();
  }

  private Object[] reportRow(JsonNode entry) {
    JsonNode row = entry.required("row");
    String day =
        text(
            row,
            "snapshotDate",
            "date",
            "day",
            "closeTimeUtc",
            "dealTimeUtc",
            "openTimeUtc",
            "triggerAtUtc");
    return new Object[] {
      text(entry, "dataset"),
      text(entry, "section"),
      text(row, "server", "platform"),
      text(row, "login"),
      text(row, "symbol", "coreSymbol"),
      text(row, "group", "groupName"),
      day != null && day.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}.*") ? day.substring(0, 10) : null,
      row.toString()
    };
  }

  private void insertRule(JsonNode row) {
    jdbc.update(
        """
        INSERT INTO risk_rule(id,source_id,rule_type,name,enabled,priority,revision,config)
        VALUES(?,?,?,?,?,?,?,?)
        """,
        row.required("id").longValue(),
        row.required("dataSourceId").longValue(),
        row.required("type").intValue(),
        text(row, "name"),
        row.path("status").asInt() != 2,
        row.path("priority").asText("medium"),
        Math.max(1, row.path("version").asInt()),
        row.toString());
  }

  private void insertAlert(JsonNode row) {
    jdbc.update(
        """
INSERT INTO risk_alert(id,source_id,rule_id,rule_type,status,priority,summary,account_login,symbol,
occurred_at,note,handled_by,detail,source_fields) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
""",
        row.required("id").longValue(),
        text(row, "dataSourceId"),
        text(row, "ruleId"),
        text(row, "ruleType"),
        text(row, "status"),
        text(row, "priority"),
        row.path("summary").asText(""),
        text(row, "login"),
        text(row, "symbol"),
        Timestamp.from(Instant.parse(text(row, "triggerTimeUtc"))),
        text(row, "note"),
        text(row, "handledByName"),
        row.path("evidence").isObject() ? row.get("evidence").toString() : row.toString(),
        alertFields(row));
  }
}
