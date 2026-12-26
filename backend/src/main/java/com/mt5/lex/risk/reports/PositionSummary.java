package com.mt5.lex.risk.reports;

import com.mt5.lex.risk.DataMode;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.ResultSetExtractor;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports/{dataset}/positions")
public class PositionSummary {
  private final DataMode mode;
  private final NamedParameterJdbcTemplate jdbc;
  private final DemoTradeCache<Map<String, Object>> summaries;
  private final DemoTradeCache<List<Map<String, Object>>> groups;

  public PositionSummary(DataMode mode, NamedParameterJdbcTemplate jdbc) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.summaries = new DemoTradeCache<>(jdbc.getJdbcTemplate());
    this.groups = new DemoTradeCache<>(jdbc.getJdbcTemplate());
  }

  private String table(String dataset, ReportFilter filter, Map<String, Object> args) {
    mode.require("DEMO");
    if (!dataset.equals("hub-open") && !dataset.equals("hub-report"))
      throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    args.put("dataset", dataset);
    args.put("section", "positions");
    return " FROM demo_trade_projection t" + filter.conditions(args);
  }

  @GetMapping("/metrics")
  @Transactional(readOnly = true)
  public Map<String, Object> metrics(
      @PathVariable String dataset,
      @RequestParam(defaultValue = "false") boolean includeSymbols,
      @ModelAttribute ReportFilter filter) {
    var args = new HashMap<String, Object>();
    String table = table(dataset, filter, args);
    String pnl =
        dataset.equals("hub-open") ? "gross_usd" : "(profit+commission+swap+fee)*usd_factor";
    return summaries.get(table + ":" + includeSymbols, args,
        () -> aggregate(table, pnl, includeSymbols, args));
  }

  private Map<String, Object> aggregate(
      String table, String pnl, boolean includeSymbols, Map<String, Object> args) {
    if (includeSymbols) {
      // Window over unrounded groups, never add rounded chart values to obtain the KPI.
      var rows = grouped(table, "symbol", pnl, true, args);
      Map<String, Object> result = new HashMap<>();
      result.put("symbols", rows);
      for (var key : List.of("trades", "lots", "pnlUsd")) {
        String total = "total_" + key;
        result.put(key, rows.isEmpty() ? 0 : rows.get(0).get(total));
        rows.forEach(row -> row.remove(total));
      }
      return result;
    }
    return jdbc.queryForMap(
        "SELECT COUNT(*) AS trades,COALESCE(SUM(lots),0) AS lots,ROUND(COALESCE(SUM("
            + pnl
            + "),0),2) AS pnlUsd"
            + table,
        args);
  }

  @GetMapping("/breakdown")
  @Transactional(readOnly = true)
  public List<Map<String, Object>> breakdown(
      @PathVariable String dataset,
      @RequestParam(defaultValue = "symbol") String dimension,
      @RequestParam(required = false) String drillSymbol,
      @ModelAttribute ReportFilter filter) {
    var params = new HashMap<String, Object>();
    String from = table(dataset, filter, params);
    if ("account".equals(dimension) && "hub-open".equals(dataset)) {
      if (drillSymbol == null || drillSymbol.isBlank())
        throw new ResponseStatusException(
            HttpStatus.BAD_REQUEST, "Account breakdown requires a symbol");
      params.put("drillSymbol", drillSymbol);
      return jdbc.queryForList(byAccountSql(from + " AND t.symbol=:drillSymbol"), params);
    }
    String key =
        switch (dimension) {
          case "symbol" -> "symbol";
          case "day" -> "event_day";
          default ->
              throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown trade dimension");
        };
    String amount =
        dataset.equals("hub-open") ? "gross_usd" : "(profit+commission+swap+fee)*usd_factor";
    return groups.get(from + ":" + key, params,
        () -> grouped(from, key, amount, false, params));
  }

  private List<Map<String, Object>> grouped(
      String from, String key, String amount, boolean totals, Map<String, Object> params) {
    String sql =
        "SELECT "
            + key
            + " AS bucket,COUNT(*) AS trades,COUNT(DISTINCT server_name,account_login) AS"
            + " accounts,SUM(IF(direction='Buy',lots,0)) AS"
            + " buyLots,SUM(IF(direction='Sell',lots,0)) AS sellLots,SUM(lots) AS"
            + " lots,SUM(IF(direction='Buy',lots,-lots)) AS netLots,ROUND(SUM("
            + amount
            + "),2) AS pnlUsd"
            + (totals
                ? ",CAST(SUM(COUNT(*)) OVER () AS SIGNED) AS total_trades,"
                    + "COALESCE(SUM(SUM(lots)) OVER (),0) AS total_lots,"
                    + "ROUND(COALESCE(SUM(SUM(" + amount + ")) OVER (),0),2) AS total_pnlUsd"
                : "")
            + from
            + " GROUP BY "
            + key
            + (key.equals("event_day")
                ? " ORDER BY bucket"
                : " ORDER BY ABS(SUM(" + amount + ")) DESC,bucket");
    return jdbc.queryForList(sql, params);
  }

  @GetMapping("/by-account.csv")
  @Transactional(readOnly = true)
  public void byAccount(
      @PathVariable String dataset,
      @ModelAttribute ReportFilter filter,
      HttpServletResponse response) {
    if (!dataset.equals("hub-open")) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    var args = new HashMap<String, Object>();
    String table = table(dataset, filter, args);
    jdbc.query(
        byAccountSql(table),
        args,
        (ResultSetExtractor<Void>)
            rs -> {
              try {
                CsvRows.write(response, "open-by-account", rs);
              } catch (IOException e) {
                throw new UncheckedIOException(e);
              }
              return null;
            });
  }

  private static String byAccountSql(String table) {
    return """
SELECT t.symbol,t.server_name AS server,t.account_login AS login,t.group_name AS groupName,
  COUNT(*) AS positions,SUM(IF(t.direction='Buy',t.lots,0)) AS longLots,
  SUM(IF(t.direction='Sell',t.lots,0)) AS shortLots,SUM(IF(t.direction='Buy',t.lots,-t.lots)) AS netLots,
  ROUND(SUM(t.gross_usd),2) AS floatingUsd
"""
        + table
        + " GROUP BY t.symbol,t.server_name,t.account_login,t.group_name ORDER BY"
        + " t.symbol,t.server_name,t.account_login,t.group_name";
  }
}
