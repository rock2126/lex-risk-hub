package com.mt5.lex.risk.source;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import com.mt5.lex.risk.admin.SecretCipher;
import jakarta.annotation.PostConstruct;
import java.sql.*;
import java.time.Duration;
import java.util.*;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public class Mt5SnapshotDatabase extends TradingDatabase {
  public static final long SOURCE_ID = 103;
  public static final String PASSWORD_PURPOSE = "mt5-snapshot/103/password";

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
  private final JdbcTemplate jdbc;
  private final SecretCipher secrets;
  private final Environment env;

  List<Map<String, Object>> reportRows(List<?> key, Query<List<Map<String, Object>>> query) {
    return reportRows.get(key, ignored -> read(query));
  }

  Map<String, Object> directory(List<?> key, Query<Map<String, Object>> query) {
    return directories.get(key, ignored -> read(query));
  }

  LiveBalanceLedger.Options balanceOptions(List<?> key, Query<LiveBalanceLedger.Options> query) {
    return balanceOptions.get(key, ignored -> read(query));
  }

  public Mt5SnapshotDatabase(Environment env, JdbcTemplate jdbc, SecretCipher secrets) {
    super(
        env,
        "mt5-snapshot",
        "mt5-snapshot",
        "mt5-snapshot-reader",
        "MT5 DB Snapshot",
        env.getProperty("risk.runtime.mt5-server-zone"));
    this.env = env;
    this.jdbc = jdbc;
    this.secrets = secrets;
  }

  @PostConstruct
  void loadStoredConfiguration() {
    try {
      var stored =
          jdbc.queryForMap(
              "SELECT jdbc_url,username,password_credential,ssl_mode,server_zone"
                  + " FROM mt5_snapshot_source WHERE source_id=103");
      configure(
          (String) stored.get("jdbc_url"),
          (String) stored.get("username"),
          secrets.decrypt((String) stored.get("password_credential"), PASSWORD_PURPOSE),
          (String) stored.get("ssl_mode"),
          (String) stored.get("server_zone"),
          false);
    } catch (EmptyResultDataAccessException missing) {
      // Environment-based configuration remains the fallback for existing installations.
    }
  }

  public void reconfigure(
      String url, String user, String password, String sslMode, String serverZone) {
    configure(url, user, password, sslMode, serverZone, true);
    reportRows.invalidateAll();
    directories.invalidateAll();
    balanceOptions.invalidateAll();
  }

  public String environment(String key) {
    return env.getProperty(key, "");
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
