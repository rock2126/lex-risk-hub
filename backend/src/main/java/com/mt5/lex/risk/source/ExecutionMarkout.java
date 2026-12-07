package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.reports.CsvRows;
import jakarta.servlet.http.HttpServletResponse;
import java.io.*;
import java.time.LocalDate;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/analysis/markout/{source}")
@Transactional(readOnly = true)
public class ExecutionMarkout {
  private final NamedParameterJdbcTemplate jdbc;
  private final DataMode mode;

  public ExecutionMarkout(NamedParameterJdbcTemplate jdbc, DataMode mode) {
    this.jdbc = jdbc;
    this.mode = mode;
  }

  /** Last quote at or before the horizon, no more than one second old. Missing quotes stay NULL. */
  private static String mid(int horizon, String table) {
    long offset = horizon * 1_000_000L;
    return """
(SELECT (q.bid+q.ask)/2 FROM %s q WHERE q.source_id=:source AND q.symbol=f.symbol
AND q.time_micro BETWEEN f.micro+%d AND f.micro+%d ORDER BY q.time_micro DESC,q.sequence_no DESC LIMIT 1)
"""
        .formatted(table, offset - 1_000_000, offset);
  }

  private static final String BASE =
      """
FROM live_observation WHERE source_id=:source AND account_login=:login AND kind IN ('open','close','trigger')
AND event_id NOT LIKE '%:in'
""";

  private String fills(String conditions, boolean paged) {
    return """
SELECT observed_at timeUtc,event_id eventId,payload->>'$.ticket' ticket,symbol,
       CAST(UNIX_TIMESTAMP(observed_at)*1000000 AS SIGNED) micro,
       payload->>'$.executionSide' executionSide,
       CAST(IF(kind='close',payload->>'$.priceClose',payload->>'$.priceOpen') AS DECIMAL(32,12)) executionPrice
"""
        + conditions
        + " ORDER BY observed_at DESC,event_id DESC"
        + (paged ? " LIMIT :size OFFSET :offset" : "");
  }

  private String query(String where, boolean paged, String quotes) {
    String sign = "CASE executionSide WHEN 'buy' THEN 1 WHEN 'sell' THEN -1 END";
    var sql = new StringBuilder("SELECT timeUtc,ticket,symbol,executionSide,executionPrice");
    for (int h : List.of(5, 30, 120))
      sql.append(",")
          .append(sign)
          .append("*(")
          .append(mid(h, quotes))
          .append("-executionPrice) AS markout")
          .append(h)
          .append("s");
    return sql + " FROM (" + fills(where, paged) + ") f ORDER BY timeUtc DESC,eventId DESC";
  }

  private String conditions(
      long source, String login, ReportDates dates, Map<String, Object> params) {
    mode.require("LIVE");
    mode.requireSource(source);
    if ((source != 102 && source != 103) || !login.matches("[0-9]{1,20}"))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Choose a trading account");
    params.put("source", source);
    params.put("login", login);
    return BASE + dates.vts(params);
  }

  private static String archive(String name, long source) {
    if (name.equals("tick")) return "quote_tick";
    if (name.equals("execution") && source == 103) return "execution_quote";
    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown quote history");
  }

  @GetMapping
  public Map<String, Object> page(
      @PathVariable long source,
      @RequestParam String login,
      @RequestParam(defaultValue = "tick") String quotes,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    if (page < 1 || size < 1 || size > 200)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
    var params = new HashMap<String, Object>();
    String where = conditions(source, login, new ReportDates(from, to), params);
    var total = jdbc.queryForObject("SELECT COUNT(*) " + where, params, Long.class);
    params.put("size", size);
    params.put("offset", (long) (page - 1) * size);
    return Map.of(
        "total",
        total,
        "rows",
        jdbc.queryForList(query(where, true, archive(quotes, source)), params));
  }

  @GetMapping("/csv")
  public void export(
      @PathVariable long source,
      @RequestParam String login,
      @RequestParam(defaultValue = "tick") String quotes,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      HttpServletResponse response) {
    var params = new HashMap<String, Object>();
    var where = conditions(source, login, new ReportDates(from, to), params);
    jdbc.query(
        query(where, false, archive(quotes, source)),
        params,
        (org.springframework.jdbc.core.ResultSetExtractor<Void>)
            rs -> {
              try {
                CsvRows.write(response, "execution-markout", rs);
              } catch (IOException e) {
                throw new UncheckedIOException(e);
              }
              return null;
            });
  }
}
