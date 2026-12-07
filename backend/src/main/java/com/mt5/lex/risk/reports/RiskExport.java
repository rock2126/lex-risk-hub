package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports/hub-risk")
public class RiskExport {
  private static final List<String> HEADERS =
      List.of(
          "Symbol",
          "Long Lots",
          "Short Lots",
          "Net Lots",
          "Long Avg Price",
          "Short Avg Price",
          "Current Price",
          "≈ Notional",
          "Floating P&L (client)",
          "Floating Change (company)",
          "Closed P&L (company)",
          "Volume (USD)",
          "Current DPM",
          "Day P&L (company)",
          "Break-even",
          "Distance to BE %",
          "Position Count",
          "Server");
  private static final List<String> FIELDS =
      List.of(
          "symbol",
          "longVolume",
          "shortVolume",
          "netVolume",
          "longAvgPrice",
          "shortAvgPrice",
          "currentPrice",
          "netNotional",
          "floatingUsd",
          "floatingChange",
          "closedPnl",
          "tradeVolumeUsd",
          "dpm",
          "todayPnl",
          "breakEven",
          "distancePct",
          "positionCount");
  private final JdbcTemplate jdbc;
  private final JsonValues json;
  private final DataMode mode;
  private final LiquidityAccounts accounts;

  public RiskExport(JdbcTemplate jdbc, JsonValues json, DataMode mode, LiquidityAccounts accounts) {
    this.jdbc = jdbc;
    this.json = json;
    this.mode = mode;
    this.accounts = accounts;
  }

  @GetMapping("/exposure.csv")
  @Transactional(readOnly = true)
  public void export(
      @RequestParam(defaultValue = "[\"\",\"\",\"\"]") String scope, HttpServletResponse response)
      throws IOException {
    mode.require("DEMO");
    String predicate =
        " FROM report_row WHERE dataset='hub-risk' AND section_name=?"
            + " AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.scopeKey'))=?";
    if (jdbc.queryForObject("SELECT COUNT(*)" + predicate, Integer.class, "totals-scoped", scope)
        == 0) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Risk scope not captured");
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM report_section WHERE dataset='hub-risk' AND"
                + " section_name='exposure-scoped'",
            Integer.class)
        == 0)
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Exposure snapshot unavailable");
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"risk-exposure-lp.csv\"");
    var out = response.getWriter();
    out.print("\ufeff\"Exposure Detail\"\r\n");
    out.print(String.join(",", HEADERS.stream().map(ReportController::quote).toList()));
    jdbc.query(
        "SELECT payload" + predicate + " ORDER BY id",
        (RowCallbackHandler)
            rs -> {
              var row = json.parse(rs.getString(1));
              var cells = new ArrayList<String>();
              for (String field : FIELDS) cells.add(cell(row.path(field)));
              cells.add(number(BigDecimal.valueOf(row.path("perServer").size())));
              out.print("\r\n" + String.join(",", cells));
            },
        "exposure-scoped",
        scope);
    out.print(
        "\r\n\r\n"
            + "\"LP Breakdown\"\r\n"
            + "\"LP\",\"Beginning\",\"Current\",\"Net Deposit\",\"A-Book P/L\"");
    for (var account : accounts.list()) {
      var current =
          account.snapshotEquity() != null
              ? account.snapshotEquity()
              : Objects.requireNonNullElse(account.manualCurrent(), BigDecimal.ZERO);
      out.print(
          "\r\n"
              + String.join(
                  ",",
                  ReportController.quote(account.label()),
                  number(account.beginning()),
                  number(current),
                  number(account.netDeposit()),
                  number(current.subtract(account.beginning()).subtract(account.netDeposit()))));
    }
  }

  private static String cell(JsonNode value) {
    return value.isNumber()
        ? number(value.decimalValue())
        : ReportController.quote(value.asText(""));
  }

  private static String number(BigDecimal value) {
    return "\"" + value.stripTrailingZeros().toPlainString() + "\"";
  }
}
