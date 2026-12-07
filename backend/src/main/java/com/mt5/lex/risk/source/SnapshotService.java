package com.mt5.lex.risk.source;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class SnapshotService {
  private final JdbcTemplate jdbc;
  private final com.mt5.lex.risk.engine.RiskEngine engine;

  public SnapshotService(
      JdbcTemplate jdbc,
      com.mt5.lex.risk.engine.RiskEngine engine) {
    this.jdbc = jdbc;
    this.engine = engine;
  }

  @Transactional
  public void replace(
      long source, Instant started, Instant cursor, SourceAdapter.Snapshot snapshot) {
    var last =
        jdbc.queryForObject(
            "SELECT last_success_at FROM risk_source WHERE id=? FOR UPDATE",
            Timestamp.class,
            source);
    if (!Objects.equals(cursor, last == null ? null : last.toInstant())
        || last != null && !started.isAfter(last.toInstant())) return;
    var rows = snapshot.items();
    if (snapshot.hasMoreDeals()) {
      engine.collect(source, snapshot.events(), false);
      jdbc.update(
          "UPDATE risk_source SET deal_cursor=?,last_success_at=?,last_error=NULL WHERE id=?",
          snapshot.cursor().toString(),
          Timestamp.from(started),
          source);
      return;
    }
    var previousTime =
        jdbc.queryForObject(
            "SELECT source_as_of FROM risk_source WHERE id=?", Timestamp.class, source);
    var events = new ArrayList<>(snapshot.events());
    Set<String> pending =
        new HashSet<>(
            jdbc.queryForList(
                "SELECT item_key FROM engine_inventory WHERE source_id=? AND kind='pending'",
                String.class,
                source));
    for (var row : rows)
      if (row.kind().equals("pending") && !pending.contains(row.key())) events.add(row.data());
    engine.collect(source, events, cursor == null);
    if (snapshot.inventoryChanged() || !events.isEmpty())
      engine.replaceSnapshotInventory(source, rows);
    boolean advanced = previousTime == null || snapshot.asOf().isAfter(previousTime.toInstant());
    if (advanced && !snapshot.asOf().equals(Instant.EPOCH)) {
      engine.recordSnapshotAccounts(source, rows, snapshot.asOf());
    }
    // A new rule can become due on a quiet feed. Its clock stays at the broker snapshot time.
    if (previousTime != null && !snapshot.asOf().equals(Instant.EPOCH))
      engine.tick(source, snapshot.asOf(), snapshot.cursor());
    jdbc.update(
        "UPDATE risk_source SET deal_cursor=?,source_as_of=?,last_success_at=?,last_error=NULL"
            + " WHERE id=?",
        snapshot.cursor().toString(),
        advanced && !snapshot.asOf().equals(Instant.EPOCH)
            ? Timestamp.from(snapshot.asOf())
            : previousTime,
        Timestamp.from(started),
        source);
  }
}
