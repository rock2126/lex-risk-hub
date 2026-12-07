package com.mt5.lex.risk.source;

import java.sql.Connection;
import java.sql.SQLException;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

/** MT5 group masks can address the broker's full symbol path. Refresh the catalog with the feed. */
@Component
public class Mt5SymbolDirectory {
  private volatile Map<String, String> paths = Map.of();
  private Instant refreshAt = Instant.EPOCH;

  synchronized void refresh(Connection connection) throws SQLException {
    Instant now = Instant.now();
    if (now.isBefore(refreshAt)) return;
    var columns =
        TradingDatabase.rows(
            connection,
            "SELECT column_name FROM information_schema.columns WHERE table_schema=DATABASE() AND"
                + " table_name='mt5_symbols' AND column_name='Path'");
    Map<String, String> updated = new HashMap<>();
    if (!columns.isEmpty()) {
      for (var row :
          TradingDatabase.rows(
              connection,
              "SELECT Symbol symbol,Path path FROM mt5_symbols WHERE Path IS NOT NULL")) {
        updated.put(row.get("symbol").toString(), row.get("path").toString());
      }
    }
    paths = Map.copyOf(updated);
    refreshAt = now.plusSeconds(60);
  }

  public Map<String, String> paths() {
    return paths;
  }
}
