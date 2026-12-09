package com.mt5.lex.risk.source;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import jakarta.annotation.PreDestroy;
import java.sql.*;
import java.time.ZoneId;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Dedicated read-only pool. The ORM, Flyway and the risk engine never receive this datasource. */
abstract class TradingDatabase {
  private volatile HikariDataSource pool;
  private volatile ZoneId zone;
  private final String label;
  private final String poolName;

  TradingDatabase(
      Environment env,
      String prefix,
      String userKey,
      String poolName,
      String label,
      String serverZone) {
    this.label = label;
    this.poolName = poolName;
    String url = env.getProperty("risk.runtime." + prefix + "-jdbc-url", "");
    zone = serverZone == null || serverZone.isBlank() ? null : ZoneId.of(serverZone);
    if (url.isBlank()) return;
    if (zone == null) throw new IllegalArgumentException("MT5 server timezone is required");
    pool = createPool(
        url,
        env.getProperty("risk.runtime." + userKey + "-user", ""),
        env.getProperty("risk.runtime." + userKey + "-password", ""),
        env.getProperty("risk.runtime." + prefix + "-ssl-mode", ""));
  }

  private HikariDataSource createPool(String url, String user, String password, String sslMode) {
    var config = new HikariConfig();
    config.setJdbcUrl(url);
    config.setUsername(user);
    config.setPassword(password);
    config.setPoolName(poolName);
    config.setMaximumPoolSize(6);
    config.setMinimumIdle(2);
    config.setKeepaliveTime(30000);
    config.setInitializationFailTimeout(-1);
    config.setConnectionTimeout(30000);
    config.setReadOnly(true);
    config.setAutoCommit(false);
    config.setTransactionIsolation("TRANSACTION_REPEATABLE_READ");
    config.setConnectionInitSql("SET SESSION TRANSACTION READ ONLY");
    config.addDataSourceProperty("useLocalSessionState", "true");
    config.addDataSourceProperty("useLocalTransactionState", "true");
    config.addDataSourceProperty("connectTimeout", "5000");
    config.addDataSourceProperty("socketTimeout", "30000");
    if (!sslMode.isBlank()) config.addDataSourceProperty("sslMode", sslMode);
    return new HikariDataSource(config);
  }

  protected synchronized void configure(
      String url, String user, String password, String sslMode, String serverZone, boolean verify) {
    ZoneId nextZone = ZoneId.of(serverZone);
    HikariDataSource nextPool = url.isBlank() ? null : createPool(url, user, password, sslMode);
    if (verify && nextPool != null) {
      try (var conn = nextPool.getConnection();
          var statement = conn.createStatement();
          var result = statement.executeQuery("SELECT 1")) {
        if (!result.next()) throw new SQLException("Connection test returned no rows");
      } catch (Exception failure) {
        nextPool.close();
        throw new org.springframework.web.server.ResponseStatusException(
            HttpStatus.BAD_GATEWAY, label + "MySQL 连接测试失败", failure);
      }
    }
    HikariDataSource previous = pool;
    pool = nextPool;
    zone = nextZone;
    if (previous != null) previous.close();
  }

  public boolean configured() {
    return pool != null;
  }

  public ZoneId zone() {
    return zone;
  }

  @PreDestroy
  public void close() {
    HikariDataSource current = pool;
    if (current != null) current.close();
  }

  interface Query<T> {
    T run(Connection conn) throws SQLException;
  }

  <T> T read(Query<T> query) {
    HikariDataSource currentPool = pool;
    if (currentPool == null)
      throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, label + "尚未配置");
    long startedAt = System.nanoTime();
    long acquiredAt = 0;
    long queryCompletedAt = 0;
    try (var conn = currentPool.getConnection()) {
      acquiredAt = System.nanoTime();
      T result = query.run(conn);
      queryCompletedAt = System.nanoTime();
      conn.commit();
      long completedAt = System.nanoTime();
      if (completedAt - startedAt >= 1_000_000_000L) {
        var stats = currentPool.getHikariPoolMXBean();
        org.slf4j.LoggerFactory.getLogger(TradingDatabase.class)
            .warn(
                "Slow snapshot read ({}, acquireMs {}, queryMs {}, commitMs {}, poolActive {},"
                    + " poolIdle {}, poolWaiting {})",
                label,
                (acquiredAt - startedAt) / 1_000_000L,
                (queryCompletedAt - acquiredAt) / 1_000_000L,
                (completedAt - queryCompletedAt) / 1_000_000L,
                stats.getActiveConnections(),
                stats.getIdleConnections(),
                stats.getThreadsAwaitingConnection());
      }
      return result;
    } catch (SQLException e) {
      Throwable cause = e;
      while (cause.getCause() != null && cause != cause.getCause()) cause = cause.getCause();
      org.slf4j.LoggerFactory.getLogger(TradingDatabase.class)
          .warn(
              "Snapshot query failed ({}, SQLState {}, code {}, cause {})",
              e.getClass().getSimpleName(),
              e.getSQLState(),
              e.getErrorCode(),
              cause.getClass().getSimpleName());
      long failedAt = System.nanoTime();
      long acquireNanos = acquiredAt == 0 ? failedAt - startedAt : acquiredAt - startedAt;
      long queryNanos =
          acquiredAt == 0
              ? 0
              : (queryCompletedAt == 0 ? failedAt : queryCompletedAt) - acquiredAt;
      var stats = currentPool.getHikariPoolMXBean();
      org.slf4j.LoggerFactory.getLogger(TradingDatabase.class)
          .warn(
              "Snapshot read timings ({}, acquireMs {}, queryMs {}, totalMs {}, poolActive {},"
                  + " poolIdle {}, poolWaiting {})",
              label,
              acquireNanos / 1_000_000L,
              queryNanos / 1_000_000L,
              (failedAt - startedAt) / 1_000_000L,
              stats.getActiveConnections(),
              stats.getIdleConnections(),
              stats.getThreadsAwaitingConnection());
      throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, label + "读取失败", e);
    }
  }

  static List<Map<String, Object>> rows(Connection conn, String sql, Object... args)
      throws SQLException {
    long startedAt = System.nanoTime();
    try (var ps = conn.prepareStatement(sql)) {
      ps.setQueryTimeout(25);
      for (int i = 0; i < args.length; i++) ps.setObject(i + 1, args[i]);
      long executeStartedAt = System.nanoTime();
      try (var rs = ps.executeQuery()) {
        long executedAt = System.nanoTime();
        var result = new ArrayList<Map<String, Object>>();
        var meta = rs.getMetaData();
        while (rs.next()) {
          var row = new LinkedHashMap<String, Object>();
          for (int col = 1; col <= meta.getColumnCount(); col++) {
            // Preserve broker wall time and 64-bit ticket precision in JSON.
            Object value =
                switch (meta.getColumnType(col)) {
                  case Types.TIMESTAMP, Types.DATE, Types.BIGINT -> rs.getString(col);
                  default -> rs.getObject(col);
                };
            row.put(meta.getColumnLabel(col), value);
          }
          result.add(row);
        }
        long completedAt = System.nanoTime();
        if (completedAt - startedAt >= 1_000_000_000L) {
          org.slf4j.LoggerFactory.getLogger(TradingDatabase.class)
              .warn(
                  "Slow snapshot result (rows {}, executeMs {}, fetchMapMs {})",
                  result.size(),
                  (executedAt - executeStartedAt) / 1_000_000L,
                  (completedAt - executedAt) / 1_000_000L);
        }
        return result;
      }
    }
  }
}
