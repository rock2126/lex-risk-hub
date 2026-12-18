package com.mt5.lex.risk.source;

import com.mt5.lex.risk.rules.LiveRuleTemplates;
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
  private final LiveRuleTemplates templates;
  private volatile long provisionedSnapshotRevision = -1;
  private final Duration interval;

  public SourcePolling(
      List<SourceAdapter> adapters,
      SnapshotService snapshots,
      JdbcTemplate jdbc,
      LiveRuleTemplates templates,
      @Value("${LEX_POLL_MS:15000}") long intervalMillis) {
    this.adapters = adapters;
    this.snapshots = snapshots;
    this.jdbc = jdbc;
    this.templates = templates;
    this.interval = Duration.ofMillis(intervalMillis);
  }

  @Override
  public void configureTasks(ScheduledTaskRegistrar registrar) {
    for (var adapter : adapters) {
      registrar.addFixedDelayTask(() -> poll(adapter), interval);
    }
  }

  private record Checkpoint(Instant lastSuccess, long revision) {}

  void poll(SourceAdapter adapter) {
    var started = Instant.now();
    var checkpoints = jdbc.query(
        "SELECT last_success_at,revision FROM risk_source WHERE id=? AND mode='LIVE' AND active",
        (rs, row) -> {
          var last = rs.getTimestamp(1);
          return new Checkpoint(last == null ? null : last.toInstant(), rs.getLong(2));
        }, adapter.sourceId());
    if (checkpoints.isEmpty()) return;
    var checkpoint = checkpoints.get(0);
    try {
      if (!adapter.readyFor(checkpoint.revision())) return;
      // A new console can receive its first snapshot connection after bootstrap.
      if (adapter.sourceId() == 103 && checkpoint.revision() > 0
          && checkpoint.revision() != provisionedSnapshotRevision) {
        templates.provision();
        provisionedSnapshotRevision = checkpoint.revision();
      }
      var cursor = checkpoint.lastSuccess();
      var snapshot = adapter.read(started, cursor);
      snapshots.replace(adapter.sourceId(), checkpoint.revision(), started, cursor, snapshot);
    } catch (RuntimeException e) {
      Throwable cause = e;
      while (cause.getCause() != null && cause != cause.getCause()) cause = cause.getCause();
      LOG.warn(
          "Read failed for source {} ({}, SQLState {})",
          adapter.sourceId(),
          cause.getClass().getSimpleName(),
          cause instanceof java.sql.SQLException sql ? sql.getSQLState() : "n/a");
      jdbc.update(
          "UPDATE risk_source SET last_error='SOURCE_READ_FAILED' WHERE id=? AND active"
              + " AND revision=? AND (last_success_at IS NULL OR last_success_at<=?)",
          adapter.sourceId(),
          checkpoint.revision(),
          java.sql.Timestamp.from(started));
    }
  }
}
