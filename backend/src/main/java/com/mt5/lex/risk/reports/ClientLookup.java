package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.io.PrintWriter;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports/hub-account")
public class ClientLookup {
  private final DataMode mode;
  private final NamedParameterJdbcTemplate jdbc;
  private final JsonValues json;

  public ClientLookup(DataMode mode, NamedParameterJdbcTemplate jdbc, JsonValues json) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.json = json;
  }

  public record Match(long id, String personId, String name, int accounts) {}

  @GetMapping("/customers")
  public List<Match> search(
      @RequestParam String q,
      @RequestParam(defaultValue = "") String server,
      @RequestParam(defaultValue = "1") int page) {
    mode.require("DEMO");
    var filter = filter(q, server);
    if (page < 1) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid page");
    var args = new java.util.HashMap<String, Object>(filter.parameters());
    args.put("offset", (page - 1L) * 50);
    return jdbc.query(
        "SELECT id,subject,query_params->>'$.name',JSON_LENGTH(query_params,'$.logins')"
            + filter.sql()
            + " ORDER BY subject,id LIMIT 51 OFFSET :offset",
        args,
        (rs, i) -> new Match(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getInt(4)));
  }

  @GetMapping("/customers/csv")
  @Transactional(readOnly = true)
  public void export(
      @RequestParam String q,
      @RequestParam(defaultValue = "") String server,
      HttpServletResponse response)
      throws IOException {
    mode.require("DEMO");
    var filter = filter(q, server);
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"client-lookup.csv\"");
    var out = response.getWriter();
    out.print('\ufeff');
    exportSection(out, filter, "Accounts", "/accounts", DealerCsv.CUSTOMER_ACCOUNTS);
    out.print("\r\n\r\n");
    exportSection(
        out, filter, "Open positions", "/positions/positions", DealerCsv.CUSTOMER_POSITIONS);
  }

  private void exportSection(
      PrintWriter out, Filter filter, String title, String pointer, DealerCsv layout) {
    out.print(ReportController.quote(title) + "\r\n" + layout.header());
    jdbc.query(
        "SELECT payload" + filter.sql() + " ORDER BY subject,id",
        filter.parameters(),
        (RowCallbackHandler)
            rs -> {
              JsonNode client = json.parse(rs.getString(1));
              for (JsonNode item : client.at(pointer)) {
                ObjectNode row = (ObjectNode) item;
                row.put("client", client.path("name").asText());
                out.print("\r\n" + layout.row(row, 0));
              }
            });
  }

  private record Filter(String sql, Map<String, String> parameters) {}

  private static Filter filter(String q, String server) {
    String term = q.strip();
    if (term.isEmpty() || term.length() > 160 || server.length() > 128)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid customer search");
    String base =
        " FROM demo_report_detail WHERE dataset='hub-account' AND section_name='client-profile' AND"
            + " ";
    if (!server.isBlank())
      return new Filter(
          base + "JSON_CONTAINS(query_params,JSON_QUOTE(:account),'$.accounts')",
          Map.of("account", server + ":" + term));
    return new Filter(
        base
            + """
              (subject=:term OR JSON_CONTAINS(query_params,JSON_QUOTE(:term),'$.logins')
               OR LOCATE(LOWER(:term),LOWER(query_params->>'$.name'))>0
               OR LOWER(query_params->>'$.email')=LOWER(:term))
              """,
        Map.of("term", term));
  }
}
