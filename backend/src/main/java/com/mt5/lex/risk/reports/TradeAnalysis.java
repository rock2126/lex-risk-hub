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

  public TradeAnalysis(com.mt5.lex.risk.DataMode mode, NamedParameterJdbcTemplate jdbc) {
    this.mode = mode;
    this.jdbc = jdbc;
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
    String where = " FROM demo_trade WHERE dataset=:dataset";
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
    var totals = jdbc.queryForMap("SELECT " + metrics + where, args);
    var rows =
        jdbc.queryForList(
            "SELECT "
                + bucket
                + " AS bucket,"
                + metrics
                + where
                + " GROUP BY "
                + bucket
                + (dimension.equals("day")
                    ? " ORDER BY bucket DESC"
                    : " ORDER BY ABS(SUM(" + gross + ")) DESC,bucket")
                + " LIMIT 100 OFFSET :offset",
            args);
    return Map.of(
        "rows",
        rows,
        "totals",
        totals,
        "total",
        jdbc.queryForObject("SELECT COUNT(*) FROM (SELECT 1" + where + " GROUP BY " + bucket
            + ") buckets", args, Long.class));
  }
}
