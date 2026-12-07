package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.reports.ReportFilter;
import com.mt5.lex.risk.reports.RoutingRules;
import java.sql.*;
import java.time.*;
import java.util.*;
import java.util.function.BiFunction;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.datasource.SingleConnectionDataSource;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

/**
 * Shape native cash deals like the captured balance ledger so all predicates and exports are
 * shared.
 */
@Service
public class LiveBalanceLedger {
  public static final JsonNode FIELDS =
      new ObjectMapper()
          .valueToTree(
              List.of(
                  "dealTimeUtc",
                  "server",
                  "login",
                  "name",
                  "dealId",
                  "group",
                  "kind",
                  "ccy",
                  "amount",
                  "amountUsd",
                  "comment"));

  public record Options(
      List<String> servers,
      List<String> groups,
      List<String> currencies,
      int offsetMinutes,
      Instant asOf) {}

  private final Mt5SnapshotDatabase mt5;
  private final DataMode mode;
  private final JdbcTemplate local;
  private final RoutingRules routing;

  public LiveBalanceLedger(
      Mt5SnapshotDatabase mt5, DataMode mode, JdbcTemplate local, RoutingRules routing) {
    this.mt5 = mt5;
    this.mode = mode;
    this.local = local;
    this.routing = routing;
  }

  String server() {
    mode.requireSource(103);
    return local.queryForObject(
        "SELECT name FROM risk_source WHERE id=103 AND active=TRUE", String.class);
  }

  public Options options(String selected) {
    String server = server();
    return mt5.balanceOptions(
        List.of(server, selected, LocalDate.now(mt5.zone())),
        conn -> {
          var groups = new TreeSet<String>();
          var currencies = new TreeSet<String>();
          if (selected.isBlank() || selected.equals(server)) {
            for (var row :
                TradingDatabase.rows(
                    conn, "SELECT `Group` groupName, Currency currency FROM mt5_groups")) {
              if (row.get("groupName") instanceof String group && !group.isBlank())
                groups.add(group);
              if (row.get("currency") instanceof String currency && !currency.isBlank())
                currencies.add(currency);
            }
          }
          var tables = partitions(conn);
          String latest =
              String.join(
                  " UNION ALL ",
                  tables.stream().map(t -> "SELECT MAX(TimeMsc) latest FROM " + t).toList());
          Instant asOf = Instant.now();
          try (var statement = conn.createStatement();
              var rows = statement.executeQuery("SELECT MAX(latest) FROM (" + latest + ") d")) {
            if (rows.next() && rows.getObject(1) != null)
              asOf = rows.getObject(1, LocalDateTime.class).atZone(mt5.zone()).toInstant();
          }
          return new Options(
              List.of(server),
              List.copyOf(groups),
              List.copyOf(currencies),
              mt5.zone().getRules().getOffset(asOf).getTotalSeconds() / 60,
              asOf);
        });
  }

  private List<String> partitions(Connection conn) throws SQLException {
    var tables = Mt5SnapshotDatabase.partitions(conn, "deals");
    if (tables.isEmpty())
      throw new ResponseStatusException(
          HttpStatus.SERVICE_UNAVAILABLE, "Missing MT5 deal partitions");
    return tables;
  }

  public <T> T read(
      ReportFilter filter,
      Map<String, Object> params,
      BiFunction<NamedParameterJdbcTemplate, String, T> query) {
    String server = server();
    params.put("balanceServer", server);
    params.put("liveBalance", true);
    return mt5.read(
        conn -> {
          var database = new JdbcTemplate(new SingleConnectionDataSource(conn, true));
          database.setFetchSize(Integer.MIN_VALUE);
          database.setQueryTimeout(120);
          var named = new NamedParameterJdbcTemplate(database);
          String book =
              filter.book() == null || filter.book().isBlank()
                  ? "'unruled'"
                  : groupBook(server, params, filter.book());
          var hasComment =
              new HashSet<>(
                  named.queryForList(
                      "SELECT TABLE_NAME FROM information_schema.columns WHERE"
                          + " table_schema=DATABASE() AND column_name='Comment' AND table_name LIKE"
                          + " 'mt5_deals_%'",
                      Map.of(), String.class));
          var selects = new ArrayList<String>();
          for (String table : partitions(conn)) {
            var utc = timeUtc(table, mt5.zone());
            var comment = hasComment.contains(table) ? "t.Comment" : "''";
            String condition = " WHERE t.Action>1";
            if (filter.fromAt() != null) {
              params.put("nativeStart", nativeBound(filter.fromAt(), filter.serverClock()));
              condition += " AND t.TimeMsc>=:nativeStart";
            }
            if (filter.toAt() != null) {
              params.put("nativeEnd", nativeBound(filter.toAt(), filter.serverClock()));
              condition += " AND t.TimeMsc<=:nativeEnd";
            }
            selects.add(
                "SELECT t.Deal id,t.TimeMsc deal_server,t.Login login,t.Action action,t.Profit"
                    + " amount,u.Name account_name,u.`Group` group_name,g.Currency ccy,"
                    + utc
                    + " deal_utc,"
                    + comment
                    + " memo,"
                    + book
                    + " book_group FROM "
                    + table
                    + " t "
                    + Mt5Tables.GROUPS
                    + condition);
          }
          String deals = String.join(" UNION ALL ", selects);
          // RateProfit is profit-currency-to-account-currency, not account-currency-to-USD.
          String amountUsd =
              "CASE ccy WHEN 'USD' THEN amount WHEN 'USC' THEN amount/100 ELSE NULL END";
          String table =
              """
(SELECT id,'hub-balance' dataset,'rows' section_name,:balanceServer server_name,login account_login,
group_name,book_group,NULL symbol,DATE(deal_utc) event_day,
JSON_OBJECT('server',:balanceServer,'login',CAST(login AS CHAR),'dealId',CAST(id AS CHAR),
'name',account_name,'group',group_name,'ccy',ccy,'amount',amount,'amountUsd',%s,'kind',%s,'comment',memo,
'dealTimeServer',DATE_FORMAT(deal_server,'%%Y-%%m-%%dT%%H:%%i:%%s.%%f'),
          'dealTimeUtc',DATE_FORMAT(deal_utc,'%%Y-%%m-%%dT%%H:%%i:%%s.%%fZ')) payload
FROM (%s) deals) balance_rows
"""
                  .formatted(amountUsd, KIND, deals);
          return query.apply(named, table);
        });
  }

  private LocalDateTime nativeBound(LocalDateTime value, Boolean serverClock) {
    return Boolean.TRUE.equals(serverClock)
        ? value
        : value.atOffset(ZoneOffset.UTC).atZoneSameInstant(mt5.zone()).toLocalDateTime();
  }

  static final String KIND =
      """
      CASE WHEN action=3 THEN 'credit' WHEN action<>2 THEN 'other'
      WHEN LOWER(memo) REGEXP '^(refund_wd|withdrawal refund)' THEN 'refund_wd'
      WHEN LOWER(memo) REGEXP '^(refund_tf|transfer refund)' THEN 'refund_tf'
      WHEN LOWER(memo) REGEXP '^transfer[ _-]in([[:space:]]|$)' THEN 'transfer_in'
      WHEN LOWER(memo) REGEXP '^transfer[ _-]out([[:space:]]|$)' THEN 'transfer_out'
      WHEN LOWER(memo) REGEXP '^transfer([[:space:]]|$)' THEN 'transfer'
      WHEN LOWER(memo) REGEXP '^(dep|deposit)([[:space:]]|$)' THEN 'deposit'
      WHEN LOWER(memo) REGEXP '^(wd|withdraw|withdrawal)([[:space:]]|$)' THEN 'withdraw'
      ELSE 'other' END
      """;

  // MT5 keeps broker wall time, and a replica need not have MySQL's IANA timezone tables installed.
  private static String timeUtc(String partition, ZoneId zone) {
    int year = Integer.parseInt(partition.substring(partition.length() - 4));
    var start = LocalDate.of(year, 1, 1).atStartOfDay(zone);
    var rules = zone.getRules();
    int offset = start.getOffset().getTotalSeconds();
    var change = rules.nextTransition(start.toInstant());
    var cases = new StringBuilder();
    while (change != null && change.getDateTimeBefore().getYear() == year) {
      cases
          .append(" WHEN t.TimeMsc<'")
          .append(change.getDateTimeBefore())
          .append("' THEN ")
          .append(offset);
      offset = change.getOffsetAfter().getTotalSeconds();
      change = rules.nextTransition(change.getInstant());
    }
    String seconds =
        cases.length() == 0 ? String.valueOf(offset) : "CASE" + cases + " ELSE " + offset + " END";
    return "TIMESTAMPADD(SECOND,-(" + seconds + "),t.TimeMsc)";
  }

  String groupBook(String server, Map<String, Object> params, String requestedBook) {
    // Book filtering classifies the current group. Account- and instrument-specific routes cannot
    // define a whole group.
    var clauses = new StringBuilder();
    for (var version : routing.list()) {
      var rule = version.rule();
      if (!Boolean.TRUE.equals(rule.enabled())
          || rule.login() != null
          || !any(rule.securityPattern())
          || !any(rule.symbolPattern())
          || rule.server() != null
              && !rule.server().isBlank()
              && !server.equalsIgnoreCase(rule.server())) continue;
      String mask = any(rule.groupPattern()) ? "*" : rule.groupPattern();
      String key = "groupRule" + version.id();
      params.put(
          key,
          mask.replace("!", "!!")
              .replace("%", "!%")
              .replace("_", "!_")
              .replace("*", "%")
              .replace("?", "_"));
      String book =
          rule.fractionA().signum() == 0
              ? "b"
              : rule.fractionA().compareTo(java.math.BigDecimal.ONE) == 0 ? "a" : "hybrid";
      clauses
          .append(" WHEN u.`Group` LIKE :")
          .append(key)
          .append(" ESCAPE '!' THEN '")
          .append(book)
          .append("'");
    }
    // Group routes default to B. The diagnostic "unruled" filter can still select only defaults.
    String fallback = "unruled".equals(requestedBook) ? "'unruled'" : "'b'";
    return clauses.length() == 0 ? fallback : "CASE" + clauses + " ELSE " + fallback + " END";
  }

  private static boolean any(String pattern) {
    return pattern == null || pattern.isBlank() || pattern.equals("*");
  }
}
