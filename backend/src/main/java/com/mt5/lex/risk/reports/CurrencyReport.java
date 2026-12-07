package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports/hub-currency")
public class CurrencyReport {
  private final JdbcTemplate jdbc;
  private final JsonValues json;
  private final DataMode mode;

  public CurrencyReport(JdbcTemplate jdbc, JsonValues json, DataMode mode) {
    this.jdbc = jdbc;
    this.json = json;
    this.mode = mode;
  }

  @GetMapping("/symbols")
  @Transactional(readOnly = true)
  public List<ObjectNode> symbols(
      @RequestParam String scope, @RequestParam(defaultValue = "") Set<String> currency) {
    mode.require("DEMO");
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM report_row WHERE dataset='hub-risk' AND"
                + " section_name='totals-scoped' AND payload->>'$.scopeKey'=?",
            Integer.class,
            scope)
        == 0) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    return jdbc
        .query(
            """
SELECT e.payload,s.payload->>'$.profitCcy' AS profitCcy FROM report_row e
LEFT JOIN report_row s ON s.dataset='hub-symrisk' AND s.section_name='rows' AND s.symbol=e.symbol
WHERE e.dataset='hub-risk' AND e.section_name='exposure-scoped' AND e.payload->>'$.scopeKey'=?
ORDER BY ABS(CAST(e.payload->>'$.netNotional' AS DECIMAL(32,8))) DESC,e.symbol
""",
            (rs, i) -> {
              var raw = json.parse(rs.getString(1));
              var row = com.fasterxml.jackson.databind.node.JsonNodeFactory.instance.objectNode();
              row.set("symbol", raw.required("symbol"));
              row.set("netLots", raw.required("netVolume"));
              row.set("netNotionalUsd", raw.required("netNotional"));
              boolean matches =
                  currency.isEmpty()
                      || !Collections.disjoint(
                          currency,
                          ReportSymbol.currencies(row.path("symbol").asText(), rs.getString(2)));
              return matches ? row : null;
            },
            scope)
        .stream()
        .filter(Objects::nonNull)
        .toList();
  }

  @GetMapping("/exposure.csv")
  @Transactional(readOnly = true)
  public void export(
      @RequestParam String scope,
      @RequestParam(defaultValue = "") Set<String> currency,
      HttpServletResponse response)
      throws IOException {
    var symbols = symbols(scope, currency);
    var balances =
        jdbc.query(
            "SELECT payload FROM report_row WHERE dataset='hub-currency' AND"
                + " section_name='currency-scoped' AND payload->>'$.scopeKey'=? ORDER BY id",
            (rs, i) -> json.parse(rs.getString(1)),
            scope);
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"currency.csv\"");
    var out = response.getWriter();
    out.print("\ufeff\"Currency exposure detail\"\r\n" + DealerCsv.CURRENCY.header());
    for (var r : balances)
      if (currency.isEmpty() || currency.contains(r.path("currency").asText()))
        out.print("\r\n" + DealerCsv.CURRENCY.row(r, 0));
    out.print("\r\n\r\n\"Symbol exposure\"\r\n" + DealerCsv.CURRENCY_SYMBOLS.header());
    for (var r : symbols) out.print("\r\n" + DealerCsv.CURRENCY_SYMBOLS.row(r, 0));
  }
}
