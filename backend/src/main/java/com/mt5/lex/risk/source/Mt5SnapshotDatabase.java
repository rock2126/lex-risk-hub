package com.mt5.lex.risk.source;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import com.mt5.lex.risk.admin.SecretCipher;
import com.zaxxer.hikari.HikariDataSource;
import jakarta.annotation.PostConstruct;
import java.sql.*;
import java.time.Duration;
import java.time.ZoneId;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.server.ResponseStatusException;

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
  private volatile long appliedRevision;

  List<Map<String, Object>> reportRows(List<?> key, Query<List<Map<String, Object>>> query) {
    return reportRows.get(List.of(appliedRevision, key), ignored -> read(query));
  }

  Map<String, Object> directory(List<?> key, Query<Map<String, Object>> query) {
    return directories.get(List.of(appliedRevision, key), ignored -> read(query));
  }

  LiveBalanceLedger.Options balanceOptions(List<?> key, Query<LiveBalanceLedger.Options> query) {
    return balanceOptions.get(List.of(appliedRevision, key), ignored -> read(query));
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
  synchronized void loadStoredConfiguration() {
    var stored = jdbc.queryForMap(
        "SELECT s.revision,c.jdbc_url,c.username,c.password_credential,c.ssl_mode,c.server_zone"
            + " FROM risk_source s LEFT JOIN mt5_snapshot_source c ON c.source_id=s.id WHERE s.id=103");
    long revision = ((Number) stored.get("revision")).longValue();
    if (revision <= appliedRevision) return;
    if (stored.get("jdbc_url") == null) {
      // An environment-based pool was initialized by the constructor.
      appliedRevision = revision;
      return;
    }
    var zone = ZoneId.of((String) stored.get("server_zone"));
    var next = createPool(
        (String) stored.get("jdbc_url"), (String) stored.get("username"),
        secrets.decrypt((String) stored.get("password_credential"), PASSWORD_PURPOSE),
        (String) stored.get("ssl_mode"));
    install(next, zone, revision);
  }

  boolean readyFor(long revision) {
    // Another replica may have committed a connection edit since the last poll.
    if (revision > appliedRevision) loadStoredConfiguration();
    return revision == appliedRevision && configured();
  }

  /** Resolve the current connection before looking up cached Live report data on this replica. */
  String requireActive() {
    return currentConnection(false).name();
  }

  // Before the first connection is configured the rule editor still accepts manual masks.
  // Once the operator disables this source neither cached nor external catalog data is served.
  long catalogRevision() {
    return currentConnection(true).revision();
  }

  long revision() {
    return appliedRevision;
  }

  private record ConnectionState(String name, long revision) {}

  private ConnectionState currentConnection(boolean allowEmpty) {
    var row = jdbc.queryForMap("SELECT name,active,revision FROM risk_source WHERE id=103 AND mode='LIVE'");
    boolean enabled = Boolean.TRUE.equals(row.get("active"))
        || row.get("active") instanceof Number n && n.intValue() == 1;
    long revision = ((Number) row.get("revision")).longValue();
    if (!enabled || !readyFor(revision) && !(allowEmpty && !configured() && revision == appliedRevision)) {
      var unavailable = new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
          enabled ? "MT5 快照数据源尚未配置" : "MT5 快照数据源已停用");
      unavailable.getBody().setProperty("code", enabled ? "SNAPSHOT_UNCONFIGURED" : "SNAPSHOT_DISABLED");
      throw unavailable;
    }
    return new ConnectionState(row.get("name").toString(), revision);
  }

  public void reconfigure(
      String url, String user, String password, String sslMode, String serverZone, long revision) {
    var zone = ZoneId.of(serverZone);
    var next = createPool(url, user, password, sslMode);
    try (var conn = next.getConnection()) {
      // A successful login alone cannot confirm that the snapshot can be read.
      for (String sql : List.of(Mt5Tables.ACCOUNT, Mt5Tables.POSITION, Mt5Tables.ORDER))
        rows(conn, sql + " LIMIT 0");
      var tables = partitions(conn, "deals");
      if (tables.isEmpty()) throw new SQLException("Missing MT5 deal partitions");
      for (String table : tables)
        rows(conn, "SELECT " + Mt5Tables.DEAL_FIELDS + " FROM " + table + " t LIMIT 0");
    } catch (Exception failure) {
      next.close();
      throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "MT5 快照连接或表结构校验失败", failure);
    }
    if (!TransactionSynchronizationManager.isSynchronizationActive()) {
      install(next, zone, revision);
      return;
    }
    TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
      @Override
      public void afterCompletion(int status) {
        if (status == STATUS_COMMITTED) install(next, zone, revision);
        else next.close();
      }
    });
  }

  private synchronized void install(HikariDataSource next, ZoneId zone, long revision) {
    if (revision <= appliedRevision) {
      next.close();
      return;
    }
    installPool(next, zone);
    appliedRevision = revision;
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
