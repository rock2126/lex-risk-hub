package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.reports.RoutingRules;
import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/mt5/dealer")
public record LiveDealerLedger(
    Mt5SnapshotDatabase db, DataMode mode, LiveBalanceLedger ledger, RoutingRules routing) {
  // Resolve today's routing rules after aggregating by account and symbol.
  private static final String IDENTITY =
      """
      CAST(t.Login AS CHAR) login,COALESCE(u.Name,'') name,COALESCE(u.`Group`,'') groupName,
      COALESCE(NULLIF(TRIM(u.Country),''),'未填写') country,g.Currency currency,t.Symbol symbol
      """;
  private static final String FX = Mt5Tables.USD_RATE;
  private static final String CLOSED_VOLUME = Mt5Tables.completeSum(
      "IF(t.Entry IN(1,2,3)," + Mt5Tables.CLOSED_LOTS + "*" + Mt5Tables.USD_PER_LOT + ",0)");
  private static final String TRADE_VOLUME = Mt5Tables.completeSum(
      "(t.VolumeExt/100000000)*" + Mt5Tables.USD_PER_LOT);
  private static final String CLOSED_PNL = Mt5Tables.completeSum(
      "IF(t.Entry IN(1,2,3),-(t.Profit+t.Commission+t.Storage+t.Fee)*(" + FX + "),0)");

  private String server() {
    mode.require("LIVE");
    return ledger.server();
  }

  private static boolean wildcard(String value) {
    return value == null || value.isBlank() || value.equals("*");
  }

  private static String book(java.math.BigDecimal fraction) {
    if (fraction.signum() == 0) return "b";
    return fraction.compareTo(java.math.BigDecimal.ONE) == 0 ? "a" : "hybrid";
  }

  private static List<RoutingRules.Version> groupRules(List<RoutingRules.Version> rules) {
    return rules.stream()
        .filter(
            v ->
                v.rule().login() == null
                    && wildcard(v.rule().symbolPattern())
                    && wildcard(v.rule().securityPattern()))
        .toList();
  }

  private static String groupBook(List<RoutingRules.Version> rules, String server, String group) {
    return book(RoutingRules.resolve(rules, server, null, group, "", "").fraction());
  }

  private void classify(
      List<Map<String, Object>> rows, String server, List<RoutingRules.Version> rules) {
    var groups = groupRules(rules);
    var turnoverRules = rules.stream().filter(v -> v.rule().login() == null).toList();
    for (var row : rows) {
      String group = Objects.toString(row.get("groupName"), "");
      String symbol = Objects.toString(row.get("symbol"), "");
      var match =
          RoutingRules.resolve(
              rules,
              server,
              Long.valueOf(row.get("login").toString()),
              row.get("groupName").toString(),
              "",
              row.get("symbol").toString());
      row.put("fractionA", match.fraction());
      row.put("coreSymbol", match.coreSymbol());
      row.put("server", server);
      row.put("book", groupBook(groups, server, group));
      row.put(
          "turnoverFractionA",
          RoutingRules.resolve(turnoverRules, server, null, group, "", symbol).fraction());
      row.put("category", match.securityResolved());
      row.put("group", row.remove("groupName"));
    }
  }

  @GetMapping("/positions")
  public List<Map<String, Object>> positions() {
    String server = server();
    var rules = routing.list();
    return db.reportRows(
        List.of("positions", server, rules),
        conn -> {
          var rows =
              TradingDatabase.rows(
                  conn,
                  "SELECT "
                      + IDENTITY
                      + """
,CAST(t.Position AS CHAR) ticket,t.TimeCreateMsc openTime,t.PriceOpen priceOpen,t.PriceCurrent priceCurrent,
t.PriceSL priceSL,t.PriceTP priceTP,t.Storage swap,t.Profit profit,t.Comment comment,
IF(t.Action=0,'buy','sell') side,t.VolumeExt/100000000 lots,
IF(t.Action=0,1,-1)*t.ContractSize*(CAST(t.VolumeExt AS DECIMAL(30,8))/100000000) netUnits,
CASE WHEN t.ContractSize>0 AND t.PriceCurrent>0 AND t.RateProfit>0 THEN
  t.ContractSize*(t.VolumeExt/100000000)*t.PriceCurrent*t.RateProfit*(%1$s) END notionalUsd,
(t.Profit+t.Storage)*(%1$s) floatingUsd,s.CurrencyBase baseCurrency,s.CurrencyProfit quoteCurrency,
IF(t.RateProfit>0,t.RateProfit*(%1$s),NULL) quoteUsdRate
FROM mt5_positions t %2$s LEFT JOIN mt5_symbols s ON s.Symbol=t.Symbol WHERE t.Action IN (0,1)
ORDER BY t.Position
"""
                          .formatted(FX, Mt5Tables.GROUPS));
          classify(rows, server, rules);
          return rows;
        });
  }

  @GetMapping("/fills")
  public List<Map<String, Object>> fills(
      @RequestParam LocalDate from,
      @RequestParam LocalDate to,
      @RequestParam(defaultValue = "") String login,
      @RequestParam(defaultValue = "false") boolean hourly,
      @RequestParam(defaultValue = "false") boolean historicalTurnover) {
    String server = server();
    var rules = routing.list();
    var dates = new ReportDates(from, to);
    var timeline = historicalTurnover ? routing.timeline() : List.<RoutingRules.Version>of();
    return db.reportRows(
        List.of("fills", server, rules, dates, login, hourly, timeline, historicalTurnover),
        conn -> {
          var result = new ArrayList<Map<String, Object>>();
          for (String table : partitions(conn, dates)) {
            var args = new ArrayList<Object>();
            String time =
                hourly
                    ? "DATE_FORMAT(t.TimeMsc,'%Y-%m-%dT%H:00:00')"
                    : "DATE_FORMAT(t.TimeMsc,'%Y-%m-%d')";
            String where = dates.mt5(args);
            if (!login.isBlank()) {
              where += " AND t.Login=?";
              args.add(login);
            }
            String query =
                "SELECT "
                    + IDENTITY
                    + ", "
                    + time
                    + " AS period, "
                    + """
COUNT(*) executions,SUM(t.Entry IN(1,2,3)) trades,
SUM(IF(t.Entry IN(1,2,3),IF(t.Entry=2,t.VolumeClosedExt,t.VolumeExt),0))/100000000 closedLots,
SUM(t.VolumeExt)/100000000 tradedLots,
%1$s closedVolumeUsd,%2$s tradeVolumeUsd,%3$s pnlUsd,
SUM(t.Entry IN(1,2,3) AND t.Profit+t.Commission+t.Storage+t.Fee>0) winningTrades
FROM %4$s t %5$s WHERE t.Action IN(0,1)
"""
                        .formatted(CLOSED_VOLUME, TRADE_VOLUME, CLOSED_PNL, table, Mt5Tables.GROUPS)
                    + where
                    + " GROUP BY 1,2,3,4,5,6,7 ORDER BY 7,1,6";
            result.addAll(TradingDatabase.rows(conn, query, args.toArray()));
          }
          classify(result, server, rules);
          if (historicalTurnover) {
            var byDay = new HashMap<LocalDate, List<RoutingRules.Version>>();
            for (var row : result) {
              var day = LocalDate.parse(row.get("period").toString().substring(0, 10));
              var active =
                  byDay.computeIfAbsent(
                      day,
                      d ->
                          RoutingRules.turnoverRulesAt(
                              timeline, d.plusDays(1).atStartOfDay(db.zone()).toInstant()));
              row.put(
                  "turnoverFractionA",
                  RoutingRules.resolve(
                          active,
                          server,
                          null,
                          row.get("group").toString(),
                          "",
                          row.get("symbol").toString())
                      .fraction());
            }
          }
          return result;
        });
  }

  @GetMapping("/reconciliation")
  public List<Map<String, Object>> reconciliation(
      @RequestParam LocalDate from, @RequestParam LocalDate to) {
    String server = server();
    var dates = new ReportDates(from, to);
    return db.reportRows(
        List.of("reconciliation", server, dates),
        conn -> {
          var rows = new ArrayList<Map<String, Object>>();
          for (String table : partitions(conn, dates)) {
            var args = new ArrayList<Object>();
            String sql =
                """
SELECT tradeDate,symbol,GROUPING(symbol) dayTotal,COUNT(*) trades,
       SUM(closedUnits)/100000000 lots,
       CASE WHEN COUNT(netUsd)=COUNT(*) THEN SUM(netUsd) END clientPnlUsd
FROM (
  SELECT DATE(t.TimeMsc) tradeDate,t.Symbol symbol,
         CAST(IF(t.Entry=2,t.VolumeClosedExt,t.VolumeExt) AS DECIMAL(38,8)) closedUnits,
         CAST(t.Profit+t.Commission+t.Storage+t.Fee AS DECIMAL(38,8))*(%s) netUsd
  FROM %s t %s WHERE t.Action IN (0,1) AND t.Entry IN (1,2,3) %s
) closed
GROUP BY tradeDate,symbol WITH ROLLUP HAVING GROUPING(tradeDate)=0
ORDER BY tradeDate,symbol
"""
                    .formatted(FX, table, Mt5Tables.GROUPS, dates.mt5(args));
            rows.addAll(TradingDatabase.rows(conn, sql, args.toArray()));
          }
          rows.forEach(row -> row.put("server", server));
          return rows;
        });
  }

  @GetMapping("/closed-report")
  public List<Map<String, Object>> closedReport(
      @RequestParam LocalDateTime fromAt,
      @RequestParam LocalDateTime toAt,
      @RequestParam(defaultValue = "30") int lookbackDays) {
    String server = server();
    var rules = groupRules(routing.list());
    var books = new HashMap<String, String>();
    return db.reportRows(
        List.of("closed", server, rules, fromAt, toAt, lookbackDays),
        conn -> {
          var rows = ClosedPositionHistory.rows(conn, fromAt, toAt, lookbackDays);
          for (var row : rows) {
            var group = Objects.toString(row.remove("groupName"), "");
            row.put("group", group);
            row.put("server", server);
            row.put("book", books.computeIfAbsent(group, key -> groupBook(rules, server, key)));
          }
          return rows;
        });
  }

  @GetMapping("/gateway-fills")
  public List<Map<String, Object>> gateways(
      @RequestParam LocalDate from, @RequestParam LocalDate to) {
    server();
    var dates = new ReportDates(from, to);
    return db.reportRows(
        List.of("gateways", dates),
        conn -> {
          var result = new ArrayList<Map<String, Object>>();
          for (String table : partitions(conn, dates)) {
            var args = new ArrayList<Object>();
            result.addAll(
                TradingDatabase.rows(
                    conn,
                    """
SELECT t.Gateway gateway,t.Symbol symbol,DATE_FORMAT(t.TimeMsc,'%%Y-%%m-%%d') day,
COUNT(*) executions,SUM(t.VolumeExt)/100000000 lots,SUM(t.VolumeGatewayExt)/100000000 gatewayLots
FROM %s t WHERE t.Action IN(0,1) AND NULLIF(TRIM(t.Gateway),'') IS NOT NULL
"""
                            .formatted(table)
                        + dates.mt5(args)
                        + " GROUP BY 1,2,3 ORDER BY day DESC,gateway,symbol",
                    args.toArray()));
          }
          return result;
        });
  }

  @GetMapping("/accounts")
  public List<Map<String, Object>> accounts() {
    String server = server();
    var accountRules = groupRules(routing.list());
    return db.reportRows(
        List.of("accounts", server, accountRules),
        conn -> {
          var rows =
              TradingDatabase.rows(
                  conn,
                  """
SELECT CAST(u.Login AS CHAR) login,CAST(u.ClientID AS CHAR) clientId,u.Name name,u.`Group` groupName,COALESCE(NULLIF(TRIM(u.Country),''),'未填写') country,
g.Currency currency,t.Balance balance,t.Equity equity,t.Margin margin,t.MarginFree marginFree,t.Floating floating,
t.Balance*(%1$s) balanceUsd,t.Equity*(%1$s) equityUsd,t.Margin*(%1$s) marginUsd,t.Floating*(%1$s) floatingUsd,
t.MarginFree*(%1$s) marginFreeUsd,(t.Equity-t.Credit)*(%1$s) netEquityUsd
FROM mt5_users u LEFT JOIN mt5_accounts t ON t.Login=u.Login LEFT JOIN mt5_groups g ON g.`Group`=u.`Group` ORDER BY u.Login
"""
                      .formatted(FX));
          for (var row : rows) {
            row.put(
                "book",
                groupBook(accountRules, server, Objects.toString(row.get("groupName"), "")));
            row.put("server", server);
            row.put("group", row.remove("groupName"));
          }
          return rows;
        });
  }

  @GetMapping("/search")
  public List<Map<String, Object>> search(@RequestParam String term) {
    server();
    if (term.isBlank()) return List.of();
    return db.read(
        conn ->
            TradingDatabase.rows(
                conn,
                """
SELECT CAST(u.Login AS CHAR) login,CAST(u.ClientID AS CHAR) clientId,u.Name name,u.`Group` groupName,u.Country country,g.Currency currency,t.Equity equity,t.Balance balance
FROM mt5_users u LEFT JOIN mt5_groups g ON g.`Group`=u.`Group` LEFT JOIN mt5_accounts t ON t.Login=u.Login
WHERE CAST(u.Login AS CHAR)=? OR CAST(u.ClientID AS CHAR)=? OR LOCATE(?,u.Name)>0 OR u.EMail=? OR u.ID=?
ORDER BY u.Login
""",
                term,
                term,
                term,
                term,
                term));
  }

  @GetMapping("/eod")
  public List<Map<String, Object>> eod(@RequestParam(required = false) LocalDate to) {
    String server = server();
    return db.reportRows(
        List.of("eod", server, to == null ? LocalDate.now(db.zone()).minusDays(1) : to),
        conn -> {
          var args = new ArrayList<Object>();
          var report = EndOfDayPositions.mt5(conn, new ReportDates(null, to), db.zone(), args);
          var rows =
              TradingDatabase.rows(
                  conn,
                  "SELECT e.*,u.Name name,u.Country country,g.Currency currency FROM ("
                      + report.sql()
                      + ") e LEFT JOIN mt5_users u ON u.Login=e.login LEFT JOIN mt5_groups g ON"
                      + " g.`Group`=u.`Group` ORDER BY e.login,e.symbol,e.positionId",
                  args.toArray());
          rows.forEach(row -> row.put("server", server));
          return rows;
        });
  }

  @GetMapping("/cash")
  public List<Map<String, Object>> cash(@RequestParam LocalDate from, @RequestParam LocalDate to) {
    String server = server();
    var groups = groupRules(routing.list());
    var dates = new ReportDates(from, to);
    return db.reportRows(
        List.of("cash", server, groups, dates),
        conn -> {
          var result = new ArrayList<Map<String, Object>>();
          for (String table : partitions(conn, dates)) {
            var args = new ArrayList<Object>();
            String deals =
                "SELECT DATE_FORMAT(t.TimeMsc,'%Y-%m-%d') period,CAST(t.Login AS CHAR)"
                    + " login,u.`Group` groupName,t.Action action,t.Comment memo,t.Profit*("
                    + FX
                    + ") amount FROM "
                    + table
                    + " t "
                    + Mt5Tables.GROUPS
                    + " WHERE t.Action=2"
                    + dates.mt5(args);
            result.addAll(
                TradingDatabase.rows(
                    conn,
                    "SELECT period,login,groupName,kind,IF(COUNT(amount)=COUNT(*),SUM(amount),NULL)"
                        + " amount FROM (SELECT d.*,"
                        + LiveBalanceLedger.KIND
                        + " kind FROM ("
                        + deals
                        + ") d) c WHERE kind IN ('deposit','withdraw') GROUP BY 1,2,3,4",
                    args.toArray()));
          }
          for (var row : result) {
            String group = Objects.toString(row.remove("groupName"), "");
            row.put("group", group);
            row.put("server", server);
            row.put("book", groupBook(groups, server, group));
          }
          return result;
        });
  }

  private static List<String> partitions(Connection conn, ReportDates dates) throws SQLException {
    var tables = Mt5SnapshotDatabase.partitions(conn, "deals");
    if (tables.isEmpty()) throw new SQLException("Missing MT5 deal history");
    return tables.stream()
        .filter(
            t -> {
              int y = Integer.parseInt(t.substring(10));
              return y >= dates.from().getYear() && y <= dates.to().getYear();
            })
        .toList();
  }
}
