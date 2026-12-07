package com.mt5.lex.risk.source;

import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.security.CompanyVisibility;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/sources")
public class SourceMonitor {
  private final com.mt5.lex.risk.DataMode mode;
  private final List<SourceAdapter> adapters;
  private final JdbcTemplate jdbc;
  private final JsonValues json;

  public SourceMonitor(
      com.mt5.lex.risk.DataMode mode,
      List<SourceAdapter> adapters,
      JdbcTemplate jdbc,
      JsonValues json) {
    this.adapters = adapters;
    this.mode = mode;
    this.jdbc = jdbc;
    this.json = json;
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
  public List<Map<String, Object>> sources() {
    var records =
        jdbc.queryForList(
            "SELECT id,name,platform,mode,intake,active,revision, (SELECT COUNT(*) FROM risk_rule r"
                + " WHERE r.source_id=s.id) AS ruleCount, (SELECT COUNT(*) FROM retained_risk_alert"
                + " a WHERE a.source_id=s.id) AS alertCount,last_success_at AS"
                + " lastSuccessAt,last_error AS lastError,source_as_of AS sourceAsOf FROM"
                + " risk_source s WHERE mode=? ORDER BY id",
            mode.name());
    for (var row : records) {
      long id = ((Number) row.get("id")).longValue();
      if (id == 103)
        row.put(
            "historyPartitions",
            jdbc.queryForList(
                "SELECT partition_name AS partitionName,CAST(last_deal AS CHAR) AS"
                    + " lastDeal,CAST(through_deal AS CHAR) AS throughDeal,complete FROM"
                    + " mt5_history_cursor ORDER BY partition_name"));
      row.put(
          "configured",
          "api".equals(row.get("intake"))
              || adapters.stream().anyMatch(a -> a.sourceId() == id && a.configured()));
    }
    return records;
  }

  @GetMapping("/{source}/snapshot")
  public Map<String, Object> snapshot(
      @PathVariable long source,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    mode.requireSource(source);
    if (page < 1 || size < 1 || size > 200)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid page");
    String table = source == 103 ? "engine_inventory" : "source_snapshot";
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
