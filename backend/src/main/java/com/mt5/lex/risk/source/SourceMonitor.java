package com.mt5.lex.risk.source;

import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.security.CompanyVisibility;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/sources")
public class SourceMonitor {
  private final com.mt5.lex.risk.DataMode mode;
  private final List<SourceAdapter> adapters;
  private final JdbcTemplate jdbc;
  private final JsonValues json;
  private final ManagerApiSources managers;
  private final NativeQuoteConfiguration quoteConfigurations;

  public SourceMonitor(
      com.mt5.lex.risk.DataMode mode,
      List<SourceAdapter> adapters,
      JdbcTemplate jdbc,
      JsonValues json,
      ManagerApiSources managers,
      NativeQuoteConfiguration quoteConfigurations) {
    this.adapters = adapters;
    this.mode = mode;
    this.jdbc = jdbc;
    this.json = json;
    this.managers = managers;
    this.quoteConfigurations = quoteConfigurations;
  }

  @org.springframework.beans.factory.annotation.Value("${LEX_POLL_MS:15000}")
  private long pollMillis;

  @GetMapping("/connections")
  public List<Map<String, Object>> connections() {
    if ("DEMO".equals(mode.name())) {
      if (options().stream().noneMatch(row -> ((Number) row.get("id")).longValue() == 2)) {
        return List.of();
      }
      return jdbc.queryForList(
          """
SELECT payload->>'$.server' AS name, LOWER(payload->>'$.state') IN ('ok','online') AS connected
FROM report_row WHERE dataset='hub-risk' AND section_name='risk-status' ORDER BY id
""");
    }
    long graceSeconds = Math.max(60, 3 * pollMillis / 1000);
    return jdbc.queryForList(
        """
SELECT s.name AS sourceName, CASE WHEN m.source_id IS NOT NULL THEN m.server_name
  WHEN s.id=103 AND s.mode='LIVE' AND s.intake='managed' THEN 'Backup Server'
  ELSE s.name END AS name,
  COALESCE(s.last_error IS NULL
  AND s.last_success_at >= UTC_TIMESTAMP(3)-INTERVAL ? SECOND, FALSE) AS connected
FROM risk_source s LEFT JOIN manager_api_source m ON m.source_id=s.id
WHERE s.mode='LIVE' AND s.active=TRUE AND s.intake IN ('managed','mt5-manager') AND s.platform='MT5'
"""
            + CompanyVisibility.current().source("s.id")
            + " ORDER BY s.id",
        graceSeconds);
  }

  @GetMapping("/options")
  public List<Map<String, Object>> options() {
    return jdbc.queryForList(
        "SELECT id,name,platform,mode,source_as_of AS sourceAsOf FROM risk_source WHERE mode=? AND"
            + " active=TRUE"
            + CompanyVisibility.current().source("id")
            + " ORDER BY id",
        mode.name());
  }

  @GetMapping
  public List<Map<String, Object>> sources(Authentication actor) {
    boolean editConnections = actor.getAuthorities().stream()
        .anyMatch(a -> a.getAuthority().equals("SOURCE_WRITE"));
    var records =
        jdbc.queryForList(
            "SELECT s.id,s.name,s.platform,s.mode,s.intake,s.active,s.revision, m.endpoint AS"
                + " managerEndpoint,m.server_address AS serverAddress,m.server_zone AS"
                + " serverZone,CASE WHEN m.source_id IS NOT NULL THEN m.server_name WHEN"
                + " s.intake='mt5-quotes' THEN SUBSTRING_INDEX(s.name,' · ',-1)"
                + " WHEN s.id=103 AND s.mode='LIVE' AND s.intake='managed' THEN 'Backup Server' END AS serverName,"
                + " (SELECT COUNT(*) FROM risk_rule r WHERE r.source_id=s.id) AS ruleCount, (SELECT"
                + " COUNT(*) FROM retained_risk_alert a WHERE a.source_id=s.id) AS"
                + " alertCount,last_success_at AS lastSuccessAt,last_error AS"
                + " lastError,source_as_of AS sourceAsOf FROM risk_source s LEFT JOIN"
                + " manager_api_source m ON m.source_id=s.id WHERE s.mode=? ORDER BY s.id",
            mode.name());
    for (var row : records) {
      long id = ((Number) row.get("id")).longValue();
      if ("mt5-manager".equals(row.get("intake")))
        row.put("streamState", managers.streamState(id));
      if (id == 103)
        row.put(
            "historyPartitions",
            jdbc.queryForList(
                "SELECT partition_name AS partitionName,CAST(last_deal AS CHAR) AS"
                    + " lastDeal,CAST(through_deal AS CHAR) AS throughDeal,complete FROM"
                    + " mt5_history_cursor ORDER BY partition_name"));
      if ("mt5-quotes".equals(row.get("intake"))) {
        if (id != NativeQuotes.SOURCE && id != NativeQuotes.REFERENCE) {
          // Historical broker identities do not own today's primary or reference feed.
          row.put("configured", false);
          row.put("archived", true);
          continue;
        }
        int feedId = quoteConfigurations.feedIdForSource(id);
        var quoteSettings = quoteConfigurations.find(feedId, id).orElse(null);
        if (quoteSettings != null && !quoteSettings.server().isBlank())
          row.put("serverName", quoteSettings.server());
        var states =
            jdbc.queryForList(
                "SELECT state,heartbeat,heartbeat>=UTC_TIMESTAMP(3)-INTERVAL 15 SECOND AS"
                    + " fresh,subscribed,tick_count AS tickCount FROM native_quote_feed WHERE"
                    + " id=?",
                feedId);
        if (!states.isEmpty()) {
          var symbols =
              jdbc.queryForList(
                  """
SELECT s.symbol,s.state,MAX(t.broker_ms) AS lastTickMs
FROM native_feed_symbol s JOIN native_quote_feed f ON f.generation=s.generation AND f.id=s.feed_id AND f.id=?
LEFT JOIN engine_inventory i ON i.source_id=? AND i.kind='tick' AND i.item_key=s.symbol
LEFT JOIN native_quote_tick t ON t.generation=f.generation
  AND t.seq=CAST(SUBSTRING_INDEX(i.payload->>'$.eventId',':',-1) AS UNSIGNED) AND t.symbol=s.symbol
  AND SUBSTRING_INDEX(SUBSTRING_INDEX(i.payload->>'$.eventId',':',2),':',-1)=f.generation
GROUP BY s.symbol,s.state ORDER BY s.symbol
""",
                  feedId,
                  id);
          states.get(0).put("symbols", symbols);
          row.put("quoteFeed", states.get(0));
          if (!"STREAMING".equals(states.get(0).get("state")))
            row.put("lastError", states.get(0).get("state"));
          else if (Boolean.FALSE.equals(states.get(0).get("fresh"))
              || (states.get(0).get("fresh") instanceof Number flag && flag.intValue() == 0))
            row.put("lastError", "STALE_FEED");
        }
      }
      row.put(
          "configured",
          "api".equals(row.get("intake"))
              || "mt5-manager".equals(row.get("intake")) && row.get("managerEndpoint") != null
              || "mt5-quotes".equals(row.get("intake"))
                  && quoteConfigurations.configured(id)
              || adapters.stream().anyMatch(a -> a.sourceId() == id && a.configured()));
    }
    if (!editConnections) {
      records.forEach(row -> {
        row.remove("managerEndpoint");
        row.remove("serverAddress");
      });
    }
    return records;
  }

  @GetMapping("/{source}/snapshot")
  @org.springframework.transaction.annotation.Transactional(readOnly = true)
  public Map<String, Object> snapshot(
      @PathVariable long source,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    mode.requireSource(source);
    if (page < 1 || size < 1 || size > 200)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid page");
    String intake =
        jdbc.queryForObject("SELECT intake FROM risk_source WHERE id=?", String.class, source);
    String table =
        source == 103 || Set.of("mt5-quotes", "mt5-manager", "api").contains(intake)
            ? "engine_inventory"
            : "source_snapshot";
    var rows =
        jdbc.query(
            "SELECT kind,payload FROM "
                + table
                + " WHERE source_id=? ORDER BY kind,item_key LIMIT ? OFFSET ?",
            (rs, i) -> Map.of("kind", rs.getString(1), "data", json.parse(rs.getString(2))),
            source,
            size,
            (long) (page - 1) * size);
    return Map.of(
        "rows",
        rows,
        "total",
        jdbc.queryForObject(
            "SELECT COUNT(*) FROM " + table + " WHERE source_id=?", Long.class, source));
  }
}
