package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/** Optional read-only VTS trading database. Margin risk remains sourced from trade-listener. */
@Component
public class VtsTradingReader {
  private final Environment env;
  private final ObjectMapper mapper;
  private final VtsTradingDatabase database;
  private final VtsSymbolDirectory symbols;

  public VtsTradingReader(
      Environment env,
      ObjectMapper mapper,
      VtsTradingDatabase database,
      VtsSymbolDirectory symbols) {
    this.symbols = symbols;
    this.env = env;
    this.database = database;
    this.mapper = mapper;
  }

  public boolean configured() {
    return database.configured();
  }

  public Instant read(
      Instant through, Instant last, List<SourceAdapter.Item> snapshot, List<ObjectNode> events) {
    if (!configured()) return null;
    return database.read(
        conn -> {
          symbols.refresh(conn);
          var accounts = new HashMap<String, ObjectNode>();
          query(
              conn,
              """
SELECT a.id,a.money,a.margin,a.isolated_margin,a.currency_unit,a.create_time,g.group_code
FROM trade_account a JOIN trade_account_group g ON g.id=a.account_group_id WHERE a.is_deleted=0
""",
              r -> {
                String id = r.getString("id");
                var row =
                    mapper
                        .createObjectNode()
                        .put("login", id)
                        .put("group", r.getString("group_code"))
                        .put("currency", r.getString("currency_unit"))
                        .put("createdAt", r.getTimestamp("create_time").toInstant().toString());
                accounts.put(id, row.deepCopy());
                row.put("balance", r.getBigDecimal("money"))
                    .put("margin", r.getBigDecimal("margin"))
                    .put("isolatedMargin", r.getBigDecimal("isolated_margin"));
                stamp(row, "account", "account:" + id + ":" + through, through);
                snapshot.add(new SourceAdapter.Item("account", id, id, null, row));
                events.add(row);
              });
          query(
              conn,
              """
SELECT id,trade_account_id,symbol,buy_sell,order_volume,start_price,margin_type,order_margin,
       stop_loss,take_profit,create_time FROM trade_bag_order WHERE status='10'
""",
              r -> {
                String login = r.getString("trade_account_id"),
                    ticket = r.getString("id"),
                    symbol = r.getString("symbol");
                var base = accounts.get(login);
                if (base == null) return;
                var row =
                    base.deepCopy()
                        .put("positionId", ticket)
                        .put("symbol", symbol)
                        .put("side", side(r.getString("buy_sell")))
                        .put("lots", r.getBigDecimal("order_volume"))
                        .put("priceOpen", r.getBigDecimal("start_price"))
                        .put("marginType", r.getString("margin_type"))
                        .put("orderMargin", r.getBigDecimal("order_margin"))
                        .put("priceSL", r.getBigDecimal("stop_loss"))
                        .put("priceTP", r.getBigDecimal("take_profit"))
                        .put("openTimeUtc", r.getTimestamp("create_time").toInstant().toString());
                stamp(row, "position", "position:" + ticket + ":" + through, through);
                snapshot.add(
                    new SourceAdapter.Item("position", login + ":" + ticket, login, symbol, row));
                events.add(row);
              });
          var from =
              last == null
                  ? through.minus(
                      Duration.ofDays(
                          env.getProperty("risk.runtime.vts-history-days", Integer.class, 31)))
                  : last.minusSeconds(60);
          try (var ps =
              conn.prepareStatement(
                  """
SELECT id,trade_account_id,bag_order_id,buy_sell,in_out,trading_volume,symbol,trade_price,
       start_price,profit,handling_fees,interest_fees,create_time FROM trade_records
WHERE create_time>=? AND create_time<=? ORDER BY create_time,id
""")) {
            ps.setTimestamp(1, Timestamp.from(from));
            ps.setTimestamp(2, Timestamp.from(through));
            ps.setFetchSize(1000);
            ps.setQueryTimeout(60);
            try (var r = ps.executeQuery()) {
              while (r.next()) {
                String login = r.getString("trade_account_id");
                if (!accounts.containsKey(login)) continue;
                String direction = side(r.getString("buy_sell")), entry = r.getString("in_out");
                if (!Set.of("10", "20").contains(entry))
                  throw new SQLException("Unsupported execution entry");
                boolean open = entry.equals("10");
                var at = r.getTimestamp("create_time").toInstant();
                var row =
                    accounts
                        .get(login)
                        .deepCopy()
                        .put("ticket", r.getString("id"))
                        .put("positionId", r.getString("bag_order_id"))
                        .put("side", open ? direction : direction.equals("buy") ? "sell" : "buy")
                        .put("executionSide", direction)
                        .put("symbol", r.getString("symbol"))
                        .put("lots", r.getBigDecimal("trading_volume"))
                        .put("priceOpen", r.getBigDecimal(open ? "trade_price" : "start_price"))
                        .put("profit", r.getBigDecimal("profit"))
                        .put("commission", r.getBigDecimal("handling_fees"))
                        .put("swap", r.getBigDecimal("interest_fees"))
                        .put("fee", BigDecimal.ZERO);
                if (!open) row.put("priceClose", r.getBigDecimal("trade_price"));
                stamp(row, open ? "open" : "close", "fill:" + r.getString("id"), at);
                events.add(row);
              }
            }
          }
          return latestTrade(conn, through);
        });
  }

  private Instant latestTrade(Connection connection, Instant through) throws SQLException {
    // A quiet account still has a last trade. Poll time is not a trading timestamp.
    String sql =
        """
        SELECT r.create_time FROM trade_records r
        JOIN trade_account a ON a.id=r.trade_account_id AND a.is_deleted=0
        JOIN trade_account_group g ON g.id=a.account_group_id
        WHERE r.create_time<=? ORDER BY r.create_time DESC LIMIT 1
        """;
    try (var statement = connection.prepareStatement(sql)) {
      statement.setTimestamp(1, Timestamp.from(through));
      statement.setQueryTimeout(30);
      try (var result = statement.executeQuery()) {
        return result.next() ? result.getTimestamp(1).toInstant() : null;
      }
    }
  }

  private void query(Connection conn, String sql, Visitor visitor) throws SQLException {
    try (var ps = conn.prepareStatement(sql)) {
      ps.setFetchSize(1000);
      ps.setQueryTimeout(60);
      try (var rs = ps.executeQuery()) {
        while (rs.next()) visitor.read(rs);
      }
    }
  }

  @FunctionalInterface
  private interface Visitor {
    void read(ResultSet rs) throws SQLException;
  }

  private static void stamp(ObjectNode row, String kind, String id, Instant at) {
    row.put("kind", kind).put("eventId", id).put("timeUtc", at.toString());
  }

  private static String side(String code) {
    return switch (code) {
      case "10" -> "buy";
      case "20" -> "sell";
      default -> throw new IllegalArgumentException("Invalid VTS trade direction");
    };
  }
}
