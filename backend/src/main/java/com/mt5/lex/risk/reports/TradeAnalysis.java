package com.mt5.lex.risk.reports;

import java.time.LocalDate;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/**
 * Aggregates the selected trades before pagination. P&L is in the client's reporting perspective.
 */
@RestController
@RequestMapping("/api/analysis")
public class TradeAnalysis {
  private final com.mt5.lex.risk.DataMode mode;
  private static final Map<String, String> DIMENSIONS =
      Map.of(
          "day",
          "event_day",
          "symbol",
          "symbol",
          "country",
          "country",
          "server",
          "server_name",
          "account",
          "CONCAT(server_name,' / ',account_login)",
          "group",
          "group_name");
  private final NamedParameterJdbcTemplate jdbc;
  private final DemoTradeCache<Map<String, Object>> summaries;
  private final DemoTradeCache<Map<String, List<String>>> groups;

  public TradeAnalysis(com.mt5.lex.risk.DataMode mode, NamedParameterJdbcTemplate jdbc) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.summaries = new DemoTradeCache<>(jdbc.getJdbcTemplate());
    this.groups = new DemoTradeCache<>(jdbc.getJdbcTemplate());
  }

  @Transactional(readOnly = true)
  @GetMapping("/trades/options")
  public Map<String, List<String>> options(
      @RequestParam(defaultValue = "closed") String book,
      @RequestParam(defaultValue = "") String server) {
    mode.require("DEMO");
    if (!book.equals("open") && !book.equals("closed"))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid trade book");
    var args = Map.of("dataset", book.equals("open") ? "hub-open" : "hub-report", "server", server);
    return groups.get("options", args, () -> choices(args));
  }

  private Map<String, List<String>> choices(Map<String, String> args) {
    String scope = " FROM report_row WHERE dataset=:dataset AND section_name='positions'";
    String selected = scope + " AND (:server='' OR server_name=:server)";
    return Map.of(
        "server",
        jdbc.queryForList(
            "SELECT DISTINCT server_name" + scope + " ORDER BY 1", args, String.class),
        "group",
        jdbc.queryForList(
            "SELECT DISTINCT group_name" + selected + " AND group_name<>'' ORDER BY 1",
            args,
            String.class),
        "symbol",
        jdbc.queryForList(
            "SELECT DISTINCT symbol" + selected + " AND symbol<>'' ORDER BY 1",
            args,
            String.class));
  }

  @Transactional(readOnly = true)
  @GetMapping("/trades")
  public Map<String, Object> trades(
      @RequestParam(defaultValue = "closed") String book,
      @RequestParam(defaultValue = "symbol") String dimension,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      @RequestParam(defaultValue = "") String server,
      @RequestParam(defaultValue = "") String login,
      @RequestParam(defaultValue = "") String symbol,
      @RequestParam(defaultValue = "") String group,
      @RequestParam(defaultValue = "1") int page) {
    mode.require("DEMO");
    String bucket = DIMENSIONS.get(dimension);
    if (bucket == null
        || page < 1
        || !(book.equals("open") || book.equals("closed"))
        || from != null && to != null && from.isAfter(to))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid analysis query");
    var args = new HashMap<String, Object>();
    args.put("dataset", book.equals("open") ? "hub-open" : "hub-report");
    args.put("offset", (long) (page - 1) * 100);
    String where = " FROM demo_trade_projection WHERE dataset=:dataset";
    var filters =
        Map.of(
            "server_name", server, "account_login", login, "symbol", symbol, "group_name", group);
    for (var e : filters.entrySet())
      if (!e.getValue().isBlank()) {
        where += " AND " + e.getKey() + "=:" + e.getKey();
        args.put(e.getKey(), e.getValue());
      }
    if (from != null) {
      where += " AND event_day>=:from";
      args.put("from", from);
    }
    if (to != null) {
      where += " AND event_day<=:to";
      args.put("to", to);
    }
    String filtered = where;
    return summaries.get(bucket + filtered, args,
        () -> aggregate(book, dimension, bucket, filtered, args));
  }

  private Map<String, Object> aggregate(
      String book, String dimension, String bucket, String where, Map<String, Object> args) {
    // Keep both sides of the fee calculation on the same basis as PositionSummary.
    // Open trades carry a broker USD valuation, closed trades convert before aggregation.
    String gross = book.equals("open") ? "gross_usd" : "profit*usd_factor";
    String metrics =
        """
        COUNT(*) AS trades, ROUND(SUM(lots),4) AS lots,
        ROUND(SUM(CASE WHEN direction='Buy' THEN lots ELSE 0 END),4) AS buyLots,
        ROUND(SUM(CASE WHEN direction='Sell' THEN lots ELSE 0 END),4) AS sellLots,
        ROUND(SUM(%1$s),2) AS grossUsd, ROUND(SUM(commission*usd_factor),2) AS commissionUsd,
        ROUND(SUM(fee*usd_factor),2) AS feeUsd, ROUND(SUM(swap*usd_factor),2) AS swapUsd,
        ROUND(SUM(%1$s+(commission+fee+swap)*usd_factor),2) AS netUsd
        """.formatted(gross);
    // ROLLUP calculates the grand total before rounding and before pagination. GROUPING
    // distinguishes a genuine NULL bucket from that total, including on an out-of-range page.
    String order = dimension.equals("day") ? "bucket DESC" : "magnitude DESC,bucket";
    String sql =
        """
        WITH aggregates AS (
          SELECT %1$s AS bucket, GROUPING(%1$s) AS grand, ABS(SUM(%2$s)) AS magnitude, %3$s
          %4$s GROUP BY %1$s WITH ROLLUP
        ), ranked AS (
          SELECT aggregates.*, COUNT(*) OVER () - 1 AS groupsFound,
                 ROW_NUMBER() OVER (ORDER BY grand DESC,%5$s) - 1 AS ordinal
          FROM aggregates
        )
        SELECT * FROM ranked
        WHERE grand=1 OR (ordinal>:offset AND ordinal<=:offset+100)
        ORDER BY ordinal
        """.formatted(bucket, gross, metrics, where, order);
    var rows = jdbc.queryForList(sql, args);
    if (rows.isEmpty()) {
      // MySQL emits no rollup row for an empty input. Preserve SQL NULL aggregate semantics.
      var empty = jdbc.queryForMap("SELECT " + metrics + where + " AND FALSE", args);
      return Map.of("rows", rows, "totals", empty, "total", 0);
    }
    long count = ((Number) rows.get(0).get("groupsFound")).longValue();
    for (var row : rows) {
      row.remove("grand");
      row.remove("magnitude");
      row.remove("groupsFound");
      row.remove("ordinal");
    }
    var totals = rows.remove(0);
    totals.remove("bucket");
    return Map.of("rows", rows, "totals", totals, "total", count);
  }
}
