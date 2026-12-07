package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.security.CompanyVisibility;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** An account identity is its source and login. A login alone is not unique across brokers. */
@RestController
public class TradingAccounts {
  private final NamedParameterJdbcTemplate jdbc;
  private final DataMode mode;
  private final JsonValues json;

  public TradingAccounts(NamedParameterJdbcTemplate jdbc, DataMode mode, JsonValues json) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.json = json;
  }

  public record Page(List<JsonNode> rows, long total, long alerts) {}

  @GetMapping("/api/reports/trading-accounts")
  @Transactional(readOnly = true)
  public Page list(
      @RequestParam(required = false) Long source,
      @RequestParam(defaultValue = "") String platform,
      @RequestParam(defaultValue = "") String keyword,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "20") int size) {
    if (page < 1 || size < 1 || size > 200)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid account page");
    var visibility = CompanyVisibility.current();
    var params = new HashMap<String, Object>();
    params.put("mode", mode.name());
    params.put("size", size);
    params.put("offset", (long) (page - 1) * size);
    String where = " WHERE s.mode=:mode AND s.active" + visibility.source("s.id");
    if (source != null) {
      mode.requireSource(source);
      where += " AND s.id=:source";
      params.put("source", source);
    }
    if (!platform.isBlank()) {
      where += " AND s.platform=:platform";
      params.put("platform", platform);
    }
    if (!keyword.isBlank()) {
      where +=
          " AND LOCATE(LOWER(:keyword),LOWER(CONCAT_WS('"
              + " ',a.login,a.payload->>'$.name',a.payload->>'$.groupName',a.payload->>'$.group')))>0";
      params.put("keyword", keyword.strip());
    }
    String seed =
        mode.name().equals("DEMO")
            ? """
SELECT CAST(payload->>'$.dataSourceId' AS UNSIGNED) source_id,account_login login,payload,id snapshot_order,
  JSON_VALUE(payload,'$.alertCount' RETURNING UNSIGNED) captured FROM report_row
WHERE dataset='accounts' AND section_name='rows'
UNION ALL
"""
            : "";
    String base =
        "WITH accounts AS ("
            + seed
            + """
SELECT i.source_id,i.item_key login,i.payload,NULL snapshot_order,NULL captured FROM engine_inventory i
JOIN risk_source s ON s.id=i.source_id WHERE i.kind='account' AND s.mode=:mode AND (s.mode='LIVE' OR s.intake='api')
), counts AS (SELECT source_id,COALESCE(NULLIF(trade_account,''),account_login) login,COUNT(*) alerts
FROM alert_console WHERE data_mode=:mode
"""
            + visibility.rules()
            + """
              GROUP BY source_id,COALESCE(NULLIF(trade_account,''),account_login))
              """;
    String from =
        " FROM accounts a JOIN risk_source s ON s.id=a.source_id LEFT JOIN counts c ON"
            + " c.source_id=a.source_id AND c.login=a.login"
            + where;
    String count =
        visibility.rules().isEmpty() ? "COALESCE(a.captured,c.alerts,0)" : "COALESCE(c.alerts,0)";
    var totals =
        jdbc.queryForMap(
            base + "SELECT COUNT(*) total,COALESCE(SUM(" + count + "),0) alerts" + from, params);
    var rows =
        jdbc.query(
            base
                + "SELECT s.id,s.name,s.platform,a.login,a.payload,"
                + count
                + " AS alerts"
                + from
                + " ORDER BY a.snapshot_order IS NULL,a.snapshot_order,alerts"
                + " DESC,s.id,LENGTH(a.login),a.login LIMIT :size OFFSET :offset",
            params,
            (rs, i) -> {
              ObjectNode row = (ObjectNode) json.parse(rs.getString(5));
              if (!row.hasNonNull("groupName") && row.has("group"))
                row.set("groupName", row.get("group"));
              if (!row.hasNonNull("floating") && row.has("profit"))
                row.set("floating", row.get("profit"));
              if (!row.hasNonNull("updatedAt") && row.has("timeUtc"))
                row.set("updatedAt", row.get("timeUtc"));
              row.retain(
                  "name",
                  "groupName",
                  "country",
                  "currency",
                  "status",
                  "balance",
                  "equity",
                  "credit",
                  "floating",
                  "marginLevel",
                  "updatedAt",
                  "margin");
              return (JsonNode)
                  row.put("dataSourceId", rs.getLong(1))
                      .put("dataSourceName", rs.getString(2))
                      .put("platform", rs.getString(3))
                      .put("login", rs.getString(4))
                      .put("alertCount", rs.getLong(6));
            });
    return new Page(
        rows,
        ((Number) totals.get("total")).longValue(),
        ((Number) totals.get("alerts")).longValue());
  }
}
