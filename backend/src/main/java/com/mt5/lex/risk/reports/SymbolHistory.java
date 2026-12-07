package com.mt5.lex.risk.reports;

import com.mt5.lex.risk.DataMode;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/reports/hub-symrisk/history")
@Transactional(readOnly = true)
public class SymbolHistory {
  private final NamedParameterJdbcTemplate jdbc;
  private final DataMode mode;

  public SymbolHistory(NamedParameterJdbcTemplate jdbc, DataMode mode) {
    this.jdbc = jdbc;
    this.mode = mode;
  }

  public record BookPoint(String at, BigDecimal aBook, BigDecimal bBook) {}

  public record ServerPoint(String at, String server, BigDecimal pnl) {}

  @GetMapping("/books")
  public List<BookPoint> books(
      @RequestParam(defaultValue = "") String server,
      @RequestParam(defaultValue = "") String book,
      @RequestParam(defaultValue = "") Set<String> symbol) {
    mode.require("DEMO");
    var params = new HashMap<String, Object>();
    params.put("server", server);
    params.put("book", book);
    // Match the capture's dimensions before applying the symbol drill-down within that capture.
    String where =
        """
        WHERE d.dataset='hub-symrisk' AND d.section_name='ab-pnl-history'
          AND COALESCE(d.query_params->>'$.server','')=:server
          AND COALESCE(d.query_params->>'$.book','')=:book
          AND JSON_LENGTH(d.query_params)=((:server<>'')+(:book<>''))
        """;
    if (!symbol.isEmpty()) {
      params.put(
          "symbols",
          symbol.stream()
              .map(s -> s.split("[.#]", 2)[0].toUpperCase(Locale.ROOT))
              .distinct()
              .toList());
      where += " AND j.core IN (:symbols)";
    }
    return jdbc.query(
        """
        SELECT j.ts,SUM(j.a),SUM(j.b) FROM demo_report_detail d
        CROSS JOIN JSON_TABLE(d.payload,'$[*]' COLUMNS(
          ts VARCHAR(45) PATH '$.ts',core VARCHAR(100) PATH '$.coreSymbol',
          a DECIMAL(30,8) PATH '$.aBook',b DECIMAL(30,8) PATH '$.bBook')) j
        """
            + where
            + " GROUP BY j.ts ORDER BY j.ts",
        params,
        (rs, i) -> new BookPoint(rs.getString(1), rs.getBigDecimal(2), rs.getBigDecimal(3)));
  }

  @GetMapping("/servers")
  public List<ServerPoint> servers(@RequestParam(defaultValue = "") String server) {
    mode.require("DEMO");
    return jdbc.query(
        """
SELECT j.ts,j.srv,j.pnl FROM demo_report_detail d
CROSS JOIN JSON_TABLE(d.payload,'$[*]' COLUMNS(
  ts VARCHAR(45) PATH '$.ts',srv VARCHAR(150) PATH '$.server',pnl DECIMAL(30,8) PATH '$.pnlUsd')) j
WHERE d.dataset='hub-symrisk' AND d.section_name='server-pnl-history' AND JSON_LENGTH(d.query_params)=0
  AND (:server='' OR j.srv=:server) ORDER BY j.ts,j.srv
""",
        Map.of("server", server),
        (rs, i) -> new ServerPoint(rs.getString(1), rs.getString(2), rs.getBigDecimal(3)));
  }
}
