package com.mt5.lex.risk.reports;

import com.mt5.lex.risk.DataMode;
import java.math.BigDecimal;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Chart series use the full filtered detail set and share its snapshot and money perspective. */
@RestController
@RequestMapping("/api/reports")
public class ReportCharts {
  private record Series(String dimension, String amount, boolean chronological) {}

  private static final Map<String, Series> SERIES =
      Map.ofEntries(
          Map.entry("hub-currency/rows", new Series("currency", "netUsd", false)),
          Map.entry("hub-symrisk/rows", new Series("symbol", "netNotionalUsd", false)),
          Map.entry("hub-nop/rows", new Series("coreSymbol", "diffUnits", false)),
          Map.entry("hub-country/rows", new Series("country", "intervalPnlUsd", false)),
          Map.entry("hub-sympnl/rows", new Series("symbol", "pnlUsd", false)),
          Map.entry("hub-clients/topProfit", new Series("login", "pnlUsd", false)),
          Map.entry("hub-clients/topLoss", new Series("login", "pnlUsd", false)),
          Map.entry("hub-eodpos/rows", new Series("symbol", "profit", false)),
          Map.entry("hub-open/positions", new Series("symbol", "profitUsd", false)),
          Map.entry("hub-daily/rows", new Series("date", "dayTotalUsd", true)));

  public record Point(String label, BigDecimal value) {}

  private final NamedParameterJdbcTemplate jdbc;
  private final DataMode mode;

  public ReportCharts(NamedParameterJdbcTemplate jdbc, DataMode mode) {
    this.jdbc = jdbc;
    this.mode = mode;
  }

  @GetMapping("/{dataset}/{section}/chart")
  @Transactional(readOnly = true)
  public List<Point> chart(
      @PathVariable String dataset,
      @PathVariable String section,
      @ModelAttribute ReportFilter filter) {
    mode.require("DEMO");
    var series = SERIES.get(dataset + "/" + section);
    if (series == null)
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "No chart for this section");
    var params = new HashMap<String, Object>();
    params.put("dataset", dataset);
    params.put("section", section);
    String dimension = "payload->>'$." + series.dimension() + "'";
    if (series.dimension().equals("login")) dimension = "CONCAT(server_name,' / ',account_login)";
    String amount = "payload->>'$." + series.amount() + "'";
    String where = filter.conditions(params);
    // Keys come exclusively from the catalog above. Values and filters are bound by JDBC.
    String sql =
        "SELECT "
            + dimension
            + " AS label,SUM(CAST("
            + amount
            + " AS DECIMAL(34,8))) AS value FROM report_row"
            + where
            + " AND "
            + amount
            + " IS NOT NULL AND "
            + amount
            + " <> 'null' GROUP BY label ORDER BY "
            + (series.chronological()
                ? "label"
                : "ABS(SUM(CAST(" + amount + " AS DECIMAL(34,8)))) DESC,label LIMIT 15");
    return jdbc.query(sql, params, (rs, i) -> new Point(rs.getString(1), rs.getBigDecimal(2)));
  }
}
