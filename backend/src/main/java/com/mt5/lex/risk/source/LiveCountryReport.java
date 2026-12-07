package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.datasource.SingleConnectionDataSource;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/mt5/country-analysis")
public record LiveCountryReport(Mt5SnapshotDatabase db, DataMode mode, LiveBalanceLedger ledger) {
  private static final String COUNTRY = "COALESCE(NULLIF(TRIM(u.Country),''),'未填写')";

  @GetMapping("/options")
  public Map<String, Object> options() {
    mode.require("LIVE");
    mode.requireSource(103);
    return db.directory(
        List.of("country-options", LocalDate.now(db.zone())),
        conn -> {
          var parts = Mt5SnapshotDatabase.partitions(conn, "deals");
          if (parts.isEmpty()) throw new SQLException("Missing deal history");
          var bounds =
              TradingDatabase.rows(
                      conn,
                      "SELECT DATE(MIN(first_day)) first_day,DATE(MAX(last_day)) last_day FROM ("
                          + String.join(
                              " UNION ALL ",
                              parts.stream()
                                  .map(
                                      p ->
                                          "SELECT MIN(TimeMsc) first_day, MAX(TimeMsc) last_day"
                                              + " FROM "
                                              + p)
                                  .toList())
                          + ") d")
                  .get(0);
          var today = LocalDate.now(db.zone()).toString();
          return Map.of(
              "serverDay",
              today,
              "serverZone",
              db.zone().getId(),
              "from",
              Objects.toString(bounds.get("first_day"), today),
              "to",
              Objects.toString(bounds.get("last_day"), today),
              "symbols",
              column(conn, "SELECT Symbol value FROM mt5_symbols ORDER BY Symbol"),
              "countries",
              column(
                  conn,
                  "SELECT DISTINCT "
                      + COUNTRY
                      + " value FROM mt5_users u UNION SELECT '未填写' ORDER BY value"));
        });
  }

  private List<Object> column(Connection conn, String sql) throws SQLException {
    return TradingDatabase.rows(conn, sql).stream().map(row -> row.get("value")).toList();
  }

  @GetMapping("/facts")
  public Map<String, Object> facts(
      @RequestParam LocalDate from,
      @RequestParam LocalDate to,
      @RequestParam(defaultValue = "") String server,
      @RequestParam(defaultValue = "") String book,
      @RequestParam(defaultValue = "") List<String> groups,
      @RequestParam(defaultValue = "") List<String> countries,
      @RequestParam(defaultValue = "") List<String> symbols) {
    mode.require("LIVE");
    var source = ledger.server();
    new ReportDates(from, to);
    if (!server.isBlank() && !source.equals(server))
      return Map.of("trades", List.of(), "positions", List.of(), "cash", List.of());
    Map<String, Object> args = new HashMap<>();
    args.put("start", from.atStartOfDay());
    args.put("end", to.plusDays(1).atStartOfDay());
    String where = "";
    if (!groups.isEmpty()) {
      args.put("groups", groups);
      where += " AND u.`Group` IN (:groups)";
    }
    if (!countries.isEmpty()) {
      args.put("countries", countries);
      where += " AND " + COUNTRY + " IN (:countries)";
    }
    if (!book.isBlank()) {
      args.put("book", book);
      where += " AND (" + ledger.groupBook(source, args, book) + ")=:book";
    }
    String scope = where;
    String product = symbols.isEmpty() ? "" : " AND t.Symbol IN (:symbols)";
    args.put("symbols", symbols);
    return db.read(
        conn -> {
          var sql = new NamedParameterJdbcTemplate(new SingleConnectionDataSource(conn, true));
          var trades = new ArrayList<Map<String, Object>>();
          var cash = new ArrayList<Map<String, Object>>();
          String fx = "CASE g.Currency WHEN 'USD' THEN 1 WHEN 'USC' THEN 0.01 END";
          String lots = "IF(t.Entry=2,t.VolumeClosedExt,t.VolumeExt)/100000000";
          String net = "(t.Profit+t.Commission+t.Storage+t.Fee)";
          var parts = Mt5SnapshotDatabase.partitions(conn, "deals");
          if (parts.isEmpty()) throw new SQLException("Missing deal history");
          for (String table : parts) {
            int year = Integer.parseInt(table.substring(10));
            if (year < from.getYear() || year > to.getYear()) continue;
            String base =
                " FROM "
                    + table
                    + " t "
                    + Mt5Tables.GROUPS
                    + " WHERE t.TimeMsc>=:start AND t.TimeMsc<:end "
                    + scope;
            trades.addAll(
                sql.queryForList(
                    "SELECT DATE_FORMAT(t.TimeMsc,'%Y-%m-%d') day,"
                        + COUNTRY
                        + " country,t.Symbol symbol, COUNT(*) trades,SUM("
                        + lots
                        + ") lots, -SUM("
                        + net
                        + "*"
                        + fx
                        + ") pnlUsd,"
                        + " SUM(IF("
                        + fx
                        + " IS NULL,1,0)) unpriced,SUM("
                        + net
                        + ">0) wins,"
                        + " SUM("
                        + lots
                        + "*t.ContractSize*t.Price*NULLIF(t.RateProfit,0)*"
                        + fx
                        + ") tradeVolumeUsd"
                        + base
                        + product
                        + " AND t.Action IN (0,1) AND t.Entry IN (1,2,3) GROUP BY 1,2,3",
                    args));
            String cashRows =
                "SELECT DATE_FORMAT(t.TimeMsc,'%Y-%m-%d') day,"
                    + COUNTRY
                    + " country,t.Action action,t.Comment memo,t.Profit*"
                    + fx
                    + " amount"
                    + base
                    + " AND t.Action=2";
            cash.addAll(
                sql.queryForList(
                    "SELECT day,country,kind,IF(COUNT(amount)=COUNT(*),SUM(amount),NULL) amount"
                        + " FROM (SELECT d.*,"
                        + LiveBalanceLedger.KIND
                        + " kind FROM ("
                        + cashRows
                        + ") d) c WHERE kind IN ('deposit','withdraw') GROUP BY day,country,kind",
                    args));
          }
          var positions =
              sql.queryForList(
                  "SELECT "
                      + COUNTRY
                      + " country,t.Symbol symbol,SUM(IF(t.Action=0,1,-1)*CAST(t.VolumeExt AS"
                      + " DECIMAL(24)))/100000000 netLots,-SUM((t.Profit+t.Storage)*"
                      + fx
                      + ") floatingUsd FROM mt5_positions t "
                      + Mt5Tables.GROUPS
                      + " WHERE t.Action IN (0,1) "
                      + scope
                      + product
                      + " GROUP BY 1,2",
                  args);
          return Map.of("trades", trades, "positions", positions, "cash", cash);
        });
  }
}
