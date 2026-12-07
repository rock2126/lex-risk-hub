package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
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
@RequestMapping("/api/reports")
public class SelectionExport {
  private record Layout(DealerCsv csv, String capture, String dimension) {}

  private static final Map<String, Layout> LAYOUTS =
      Map.of(
          "hub-country",
          new Layout(DealerCsv.COUNTRY, "value-by-country", "country"),
          "hub-sympnl",
          new Layout(DealerCsv.SYMBOL_PNL, "symbol-pnl", "symbol"),
          "hub-symrisk",
          new Layout(DealerCsv.SYMBOL_RISK, "symbol-risk", "symbol"));
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final JsonValues json;

  public SelectionExport(JdbcTemplate jdbc, DataMode mode, JsonValues json) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.json = json;
  }

  @GetMapping("/{dataset}/selection.csv")
  @Transactional(readOnly = true)
  public void export(
      @PathVariable String dataset,
      @RequestParam(required = false) Long captureId,
      @RequestParam(defaultValue = "") Set<String> selected,
      HttpServletResponse response)
      throws IOException {
    mode.require("DEMO");
    var format = LAYOUTS.get(dataset);
    if (format == null) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    List<JsonNode> rows;
    if (captureId == null)
      rows =
          jdbc.query(
              "SELECT payload FROM report_row WHERE dataset=? AND section_name='rows' ORDER BY id",
              (rs, i) -> json.parse(rs.getString(1)),
              dataset);
    else {
      var payload =
          jdbc
              .query(
                  "SELECT payload FROM demo_report_detail WHERE id=? AND dataset=? AND"
                      + " section_name=?",
                  (rs, i) -> json.parse(rs.getString(1)),
                  captureId,
                  dataset,
                  format.capture())
              .stream()
              .findFirst()
              .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
      rows = new ArrayList<>();
      (payload.isArray() ? payload : payload.required("rows")).forEach(rows::add);
    }
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"" + dataset + ".csv\"");
    var out = response.getWriter();
    out.print('\ufeff');
    out.print(format.csv().header());
    int rank = 0;
    for (var row : rows) {
      if (selected.isEmpty() || selected.contains(row.path(format.dimension()).asText()))
        out.print("\r\n" + format.csv().row(row, ++rank));
    }
  }
}
