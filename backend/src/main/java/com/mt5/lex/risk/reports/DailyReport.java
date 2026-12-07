package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.LocalDate;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports/hub-daily/series")
public class DailyReport {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final JsonValues json;

  public DailyReport(JdbcTemplate jdbc, DataMode mode, JsonValues json) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.json = json;
  }

  @GetMapping
  @Transactional(readOnly = true)
  public List<JsonNode> rows(
      @RequestParam LocalDate from, @RequestParam LocalDate to, @RequestParam String scope) {
    mode.require("DEMO");
    if (to.isBefore(from))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid date range");
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM report_row WHERE dataset='hub-risk' AND"
                + " section_name='totals-scoped' AND payload->>'$.scopeKey'=?",
            Integer.class,
            scope)
        == 0) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Scope not captured");
    var keys = json.parse(scope);
    // End-of-day valuations may be restated. Prefer the observation taken for the exact report
    // interval.
    var exact =
        jdbc.query(
            """
SELECT payload FROM demo_report_detail WHERE dataset='hub-daily' AND section_name='daily'
AND query_params->>'$.from'=? AND query_params->>'$.to'=?
AND COALESCE(query_params->>'$.server','')=? AND COALESCE(query_params->>'$.groups','')=?
AND COALESCE(query_params->>'$.book','')=? ORDER BY id LIMIT 1
""",
            (rs, i) -> json.parse(rs.getString(1)),
            from.toString(),
            to.toString(),
            keys.get(0).asText(),
            keys.get(1).asText(),
            keys.get(2).asText());
    if (!exact.isEmpty()) {
      var doc = exact.get(0);
      var list = new ArrayList<JsonNode>();
      (doc.isArray() ? doc : doc.required("rows")).forEach(list::add);
      list.sort(Comparator.comparing((JsonNode row) -> row.required("date").asText()).reversed());
      return list;
    }
    return jdbc.query(
        """
        SELECT payload FROM report_row WHERE dataset='hub-daily' AND section_name='daily-scoped'
        AND payload->>'$.scopeKey'=? AND event_day BETWEEN ? AND ? ORDER BY event_day DESC,id
        """,
        (rs, i) -> json.parse(rs.getString(1)),
        scope,
        from,
        to);
  }

  @GetMapping("/csv")
  @Transactional(readOnly = true)
  public void export(
      @RequestParam LocalDate from,
      @RequestParam LocalDate to,
      @RequestParam String scope,
      HttpServletResponse response)
      throws IOException {
    var rows = rows(from, to, scope);
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"daily.csv\"");
    var out = response.getWriter();
    out.print('\ufeff');
    out.print(DealerCsv.DAILY.header());
    for (var row : rows) out.print("\r\n" + DealerCsv.DAILY.row(row, 0));
  }
}
