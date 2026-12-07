package com.mt5.lex.risk.source;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import java.sql.*;
import java.time.Duration;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class Mt5SnapshotDatabase extends TradingDatabase {
  // Callers validate source access before each lookup. Routing-dependent keys include current
  // rules.
  private final Cache<List<?>, List<Map<String, Object>>> reportRows =
      Caffeine.newBuilder()
          .expireAfterWrite(Duration.ofSeconds(10))
          .maximumWeight(50_000)
          .weigher((List<?> key, List<Map<String, Object>> rows) -> Math.max(1, rows.size()))
          .build();
  private final Cache<List<?>, Map<String, Object>> directories =
      Caffeine.newBuilder().expireAfterWrite(Duration.ofSeconds(60)).maximumSize(16).build();
  private final Cache<List<?>, LiveBalanceLedger.Options> balanceOptions =
      Caffeine.newBuilder().expireAfterWrite(Duration.ofSeconds(30)).maximumSize(16).build();

  List<Map<String, Object>> reportRows(List<?> key, Query<List<Map<String, Object>>> query) {
    return reportRows.get(key, ignored -> read(query));
  }

  Map<String, Object> directory(List<?> key, Query<Map<String, Object>> query) {
    return directories.get(key, ignored -> read(query));
  }

  LiveBalanceLedger.Options balanceOptions(List<?> key, Query<LiveBalanceLedger.Options> query) {
    return balanceOptions.get(key, ignored -> read(query));
  }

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
