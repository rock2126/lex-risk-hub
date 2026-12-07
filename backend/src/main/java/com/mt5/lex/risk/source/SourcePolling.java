package com.mt5.lex.risk.source;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.SchedulingConfigurer;
import org.springframework.scheduling.config.ScheduledTaskRegistrar;
import org.springframework.stereotype.Component;

/** Each feed completes its own read before scheduling the next one. */
@Component
public class SourcePolling implements SchedulingConfigurer {
  private static final org.slf4j.Logger LOG =
      org.slf4j.LoggerFactory.getLogger(SourcePolling.class);
  private final List<SourceAdapter> adapters;
  private final SnapshotService snapshots;
  private final JdbcTemplate jdbc;
  private final Duration interval;

  public SourcePolling(
      List<SourceAdapter> adapters,
      SnapshotService snapshots,
      JdbcTemplate jdbc,
      @Value("${LEX_POLL_MS:${FINCTRA_POLL_MS:15000}}") long intervalMillis) {
    this.adapters = adapters;
    this.snapshots = snapshots;
    this.jdbc = jdbc;
    this.interval = Duration.ofMillis(intervalMillis);
  }

  @Override
  public void configureTasks(ScheduledTaskRegistrar registrar) {
    for (var adapter : adapters) {
      if (adapter.configured()) registrar.addFixedDelayTask(() -> poll(adapter), interval);
    }
  }

  private void poll(SourceAdapter adapter) {
    var started = Instant.now();
    try {
      var last =
          jdbc.queryForObject(
              "SELECT last_success_at FROM risk_source WHERE id=?",
              java.sql.Timestamp.class,
              adapter.sourceId());
      var cursor = last == null ? null : last.toInstant();
      var snapshot = adapter.read(started, cursor);
      snapshots.replace(adapter.sourceId(), started, cursor, snapshot);
    } catch (RuntimeException e) {
      Throwable cause = e;
      while (cause.getCause() != null && cause != cause.getCause()) cause = cause.getCause();
      LOG.warn(
          "Read failed for source {} ({}, SQLState {})",
          adapter.sourceId(),
          cause.getClass().getSimpleName(),
          cause instanceof java.sql.SQLException sql ? sql.getSQLState() : "n/a");
      jdbc.update(
          "UPDATE risk_source SET last_error='SOURCE_READ_FAILED' WHERE id=? AND (last_success_at"
              + " IS NULL OR last_success_at<=?)",
          adapter.sourceId(),
          java.sql.Timestamp.from(started));
    }
  }
}
