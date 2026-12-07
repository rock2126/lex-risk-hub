package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.io.PrintWriter;
import java.util.*;
import java.util.stream.Stream;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports")
@Transactional(readOnly = true)
public class BoardExport {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final JsonValues json;

  public BoardExport(JdbcTemplate jdbc, DataMode mode, JsonValues json) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.json = json;
  }

  @GetMapping("/{dataset}/boards.csv")
  public void boards(
      @PathVariable String dataset,
      @RequestParam long captureId,
      @RequestParam(defaultValue = "profit") String board,
      @RequestParam(defaultValue = "") String search,
      HttpServletResponse response)
      throws IOException {
    mode.require("DEMO");
    String section =
        switch (dataset) {
          case "hub-recent" -> "recent-pnl";
          case "hub-clients" ->
              board.equals("all") ? "client-leaderboard-export" : "client-leaderboard";
          default -> throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        };
    boolean recent = section.equals("recent-pnl");
    if (!(recent ? Set.of("profit", "loss") : Set.of("profit", "loss", "all")).contains(board)
        || search.length() > 200) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
    JsonNode data =
        jdbc
            .query(
                "SELECT payload FROM demo_report_detail WHERE id=? AND section_name=? AND"
                    + " dataset=?",
                (rs, i) -> json.parse(rs.getString(1)),
                captureId,
                section,
                dataset)
            .stream()
            .findFirst()
            .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
    if (recent && !data.has("lossRows"))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Select a dated board");
    var out = writer(response, dataset + "-" + (recent ? "boards" : board));
    String needle = search.toLowerCase(Locale.ROOT);
    if (recent) {
      out.print("Board,Server,Account,Name,Country,Range Realised P&L (client)");
      for (String side : List.of("Profit", "Loss")) {
        for (var row : data.path(side.equals("Profit") ? "rows" : "lossRows")) {
          if ((side.equals("Profit")
                  ? row.path("pnlUsd").decimalValue().signum() > 0
                  : row.path("pnlUsd").decimalValue().signum() < 0)
              && matches(row, needle))
            out.print("\r\n" + ReportController.quote(side) + "," + DealerCsv.RECENT.row(row, 0));
        }
      }
    } else {
      out.print(DealerCsv.CLIENTS.header());
      int rank = 0;
      for (var row :
          data.path(
              board.equals("all") ? "rows" : board.equals("profit") ? "topProfit" : "topLoss")) {
        if (matches(row, needle)) out.print("\r\n" + DealerCsv.CLIENTS.row(row, ++rank));
      }
    }
  }

  private boolean matches(JsonNode row, String search) {
    return search.isEmpty()
        || Stream.of("login", "name", "country", "group", "server")
            .anyMatch(key -> row.path(key).asText("").toLowerCase(Locale.ROOT).contains(search));
  }

  @GetMapping("/hub-nop/overview.csv")
  public void nop(HttpServletResponse response) throws IOException {
    mode.require("DEMO");
    var lpNames = new LinkedHashMap<String, String>();
    jdbc.query(
        "SELECT payload FROM demo_report_detail WHERE dataset='hub-nop' AND"
            + " section_name='lp-accounts' ORDER BY id LIMIT 1",
        rs -> {
          for (var lp : json.parse(rs.getString(1)))
            lpNames.put(lp.path("lpKey").asText(), lp.path("displayName").asText());
        });
    var rows =
        jdbc.query(
            "SELECT payload FROM report_row WHERE dataset='hub-nop' AND section_name='rows' ORDER"
                + " BY ABS(CAST(payload->>'$.diffUnits' AS DECIMAL(30,12))) DESC,id",
            (rs, i) -> json.parse(rs.getString(1)));
    for (var row : rows)
      for (var lp : row.path("byLp"))
        lpNames.putIfAbsent(lp.path("lpKey").asText(), lp.path("displayName").asText());
    var header = new ArrayList<>(List.of("Core", "Expected Hedge (A-book)"));
    header.addAll(lpNames.values());
    header.addAll(List.of("Diff = Expected − ΣLP", "Sweep", "Server Net (all servers)"));
    var out = writer(response, "nop");
    out.print(String.join(",", header.stream().map(ReportController::quote).toList()));
    for (var row : rows) {
      var amounts = new HashMap<String, String>();
      for (var lp : row.path("byLp"))
        amounts.put(lp.path("lpKey").asText(), lp.path("units").asText(""));
      var cells =
          new ArrayList<>(
              List.of(
                  ReportController.quote(row.path("coreSymbol").asText()),
                  row.path("expectedAUnits").asText("")));
      for (var lp : lpNames.keySet()) cells.add(amounts.getOrDefault(lp, ""));
      for (String key : List.of("diffUnits", "sweepUnits", "serverNetUnits"))
        cells.add(row.path(key).asText(""));
      out.print("\r\n" + String.join(",", cells));
    }
  }

  private PrintWriter writer(HttpServletResponse response, String filename) throws IOException {
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"" + filename + ".csv\"");
    var writer = response.getWriter();
    writer.print('\ufeff');
    return writer;
  }
}
