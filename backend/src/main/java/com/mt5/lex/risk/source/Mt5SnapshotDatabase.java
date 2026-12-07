package com.mt5.lex.risk.source;

import java.sql.*;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class Mt5SnapshotDatabase extends TradingDatabase {
  public Mt5SnapshotDatabase(Environment env) {
    super(
        env,
        "mt5-snapshot",
        "mt5-snapshot",
        "mt5-snapshot-reader",
        "MT5 快照",
        env.getProperty("risk.runtime.mt5-server-zone"));
  }

  static List<String> partitions(Connection conn, String family) throws SQLException {
    if (!Set.of("deals", "daily", "orders").contains(family))
      throw new IllegalArgumentException("Unknown partition family");
    String prefix = "mt5_" + family + "_";
    return rows(
            conn,
            "SELECT TABLE_NAME AS tbl FROM information_schema.tables WHERE table_schema=DATABASE()"
                + " AND table_name LIKE ? ORDER BY table_name",
            prefix + "%")
        .stream()
        .map(r -> r.get("tbl").toString())
        .filter(t -> t.matches(prefix + "[0-9]{4}"))
        .toList();
  }
}
