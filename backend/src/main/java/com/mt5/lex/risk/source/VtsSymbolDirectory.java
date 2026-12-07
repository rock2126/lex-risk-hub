package com.mt5.lex.risk.source;

import java.sql.*;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

/** The catalog and the risk engine use the same VTS group hierarchy. */
@Component
public class VtsSymbolDirectory {
  private volatile Map<String, String> paths = Map.of();
  private Instant refreshAt = Instant.EPOCH;

  synchronized void refresh(Connection conn) throws SQLException {
    if (Instant.now().isBefore(refreshAt)) return;
    try {
      read(conn);
    } catch (SQLException error) {
      // Older read-only grants may cover trades without granting access to contract metadata.
      if (error.getSQLState() == null || !error.getSQLState().startsWith("42")) throw error;
      refreshAt = Instant.now().plusSeconds(60);
      org.slf4j.LoggerFactory.getLogger(VtsSymbolDirectory.class)
          .warn(
              "VTS symbol paths unavailable to collector (SQLState {}, code {})",
              error.getSQLState(),
              error.getErrorCode());
    }
  }

  public Map<String, String> paths() {
    return paths;
  }

  synchronized List<ProductCatalog.Product> read(Connection conn) throws SQLException {
    var groups = new HashMap<String, Map<String, Object>>();
    for (var group :
        TradingDatabase.rows(
            conn, "SELECT id,parent_id parent,group_name name FROM trade_symbol_group"))
      groups.put(group.get("id").toString(), group);
    var products = new ArrayList<ProductCatalog.Product>();
    var next = new HashMap<String, String>();
    for (var row :
        TradingDatabase.rows(
            conn,
            """
SELECT s.symbol,s.symbol_group_id groupId,s.symbol_decimal digits,c.contract_size contractSize,c.profit_currency currencyProfit
FROM trade_symbols s LEFT JOIN trade_symbol_conf c ON c.id=s.symbol_conf_id
WHERE s.is_deleted=0 ORDER BY s.symbol
""")) {
      String symbol = (String) row.get("symbol");
      String category = categoryPath(groups, Objects.toString(row.get("groupId"), ""));
      String path = category.isEmpty() ? symbol : category + "\\" + symbol;
      next.put(symbol, path);
      products.add(
          new ProductCatalog.Product(
              symbol,
              path,
              category,
              row.get("digits"),
              row.get("contractSize"),
              (String) row.get("currencyProfit")));
    }
    paths = Map.copyOf(next);
    refreshAt = Instant.now().plusSeconds(60);
    return products;
  }

  private static String categoryPath(Map<String, Map<String, Object>> groups, String id) {
    var parts = new ArrayDeque<String>();
    var seen = new HashSet<String>();
    while (groups.containsKey(id) && seen.add(id)) {
      var group = groups.get(id);
      if (group.get("name") != null) parts.addFirst(group.get("name").toString());
      id = Objects.toString(group.get("parent"), "");
    }
    return String.join("\\", parts);
  }
}
