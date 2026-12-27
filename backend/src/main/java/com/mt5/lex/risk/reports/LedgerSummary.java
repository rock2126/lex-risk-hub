package com.mt5.lex.risk.reports;

import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.source.LiveBalanceLedger;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/reports")
@Transactional(readOnly = true)
public class LedgerSummary {
  private final NamedParameterJdbcTemplate jdbc;
  private final DataMode mode;

  private final LiveBalanceLedger live;
  private final DemoTradeCache<List<SnapshotDay>> snapshotDays;
  private final DemoTradeCache<PositionTotals> snapshotTotals;

  public LedgerSummary(NamedParameterJdbcTemplate jdbc, DataMode mode, LiveBalanceLedger live) {
    this.live = live;
    this.snapshotDays = new DemoTradeCache<>(jdbc.getJdbcTemplate());
    this.snapshotTotals = new DemoTradeCache<>(jdbc.getJdbcTemplate());
    this.jdbc = jdbc;
    this.mode = mode;
  }

  public record SnapshotDay(String day, String platform, String server, long positions) {}

  @GetMapping("/hub-eodpos/snapshot-days")
  public List<SnapshotDay> days() {
    mode.require("DEMO");
    return snapshotDays.get("hub-eodpos/days", Map.of(), () -> jdbc.query(
        "SELECT event_day,payload->>'$.platform' platform,server_name,COUNT(*) FROM report_row"
            + " WHERE dataset='hub-eodpos' AND section_name='rows' GROUP BY"
            + " event_day,platform,server_name ORDER BY event_day DESC,platform,server_name",
        (rs, i) ->
            new SnapshotDay(rs.getString(1), rs.getString(2), rs.getString(3), rs.getLong(4))));
  }

  public record PositionTotals(
      long positions, long accounts, BigDecimal lots, BigDecimal profit, String currency) {}

  @GetMapping("/hub-eodpos/totals")
  public PositionTotals positions(@ModelAttribute ReportFilter filter) {
    mode.require("DEMO");
    var params = params("hub-eodpos");
    String sql =
        """
SELECT COUNT(*),COUNT(DISTINCT server_name,account_login),
  SUM(CAST(payload->>'$.lots' AS DECIMAL(30,8))),
  SUM(CAST(payload->>'$.profit' AS DECIMAL(30,8))),
  CASE WHEN COUNT(DISTINCT payload->>'$.currency')=1 THEN MIN(payload->>'$.currency') ELSE NULL END
FROM report_row
"""
            + filter.conditions(params);
    return snapshotTotals.get(sql, params, () -> jdbc.queryForObject(
        sql,
        params,
        (rs, i) ->
            new PositionTotals(
                rs.getLong(1),
                rs.getLong(2),
                rs.getBigDecimal(3),
                rs.getBigDecimal(4),
                rs.getString(5))));
  }

  public record CashFlow(String kind, long entries, BigDecimal amountUsd, long unconverted) {}

  @GetMapping("/hub-balance/totals")
  public List<CashFlow> balance(@ModelAttribute ReportFilter filter) {
    var params = params("hub-balance");
    if (mode.name().equals("LIVE"))
      return live.read(filter, params, (db, table) -> cashTotals(filter, params, db, table));
    return cashTotals(filter, params, jdbc, "report_row");
  }

  private List<CashFlow> cashTotals(
      ReportFilter filter,
      Map<String, Object> params,
      NamedParameterJdbcTemplate db,
      String table) {
    String sql =
        """
        SELECT payload->>'$.kind' AS kind, COUNT(*),
          SUM(CAST(NULLIF(payload->>'$.amountUsd','null') AS DECIMAL(30,8))),
          COUNT(*)-COUNT(NULLIF(payload->>'$.amountUsd','null'))
        FROM
        """
            + table
            + filter.conditions(params)
            + " GROUP BY kind ORDER BY kind";
    return db.query(
        sql,
        params,
        (rs, i) ->
            new CashFlow(rs.getString(1), rs.getLong(2), rs.getBigDecimal(3), rs.getLong(4)));
  }

  @GetMapping("/hub-balance/options")
  public LiveBalanceLedger.Options balanceOptions(@RequestParam(defaultValue = "") String server) {
    if (mode.name().equals("LIVE")) return live.options(server);
    var params = Map.of("server", server);
    var servers =
        jdbc.queryForList(
            "SELECT DISTINCT server_name FROM report_row WHERE dataset='hub-balance' AND"
                + " section_name='rows' ORDER BY server_name",
            params,
            String.class);
    var groups =
        jdbc.queryForList(
            """
SELECT DISTINCT group_name FROM report_row WHERE dataset IN ('hub-risk','hub-balance','hub-account') AND group_name IS NOT NULL AND group_name<>'' AND (:server='' OR server_name=:server) ORDER BY group_name
""",
            params,
            String.class);
    var currencies =
        jdbc.queryForList(
            """
SELECT DISTINCT payload->>'$.ccy' ccy FROM report_row WHERE dataset='hub-balance' AND section_name='rows' AND (:server='' OR server_name=:server) ORDER BY ccy
""",
            params,
            String.class);
    // The captured balance audit and its serving/server clock are from 2026-12-02 (broker UTC+3).
    return new LiveBalanceLedger.Options(
        servers, groups, currencies, 180, java.time.Instant.parse("2026-12-02T19:02:38Z"));
  }

  private Map<String, Object> params(String dataset) {
    var params = new HashMap<String, Object>();
    params.put("dataset", dataset);
    params.put("section", "rows");
    return params;
  }
}
