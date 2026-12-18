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

  public SnapshotService(JdbcTemplate jdbc, com.mt5.lex.risk.engine.RiskEngine engine) {
    this.jdbc = jdbc;
    this.engine = engine;
  }

  @Transactional
  public void replace(
      long source, long revision, Instant started, Instant cursor, SourceAdapter.Snapshot snapshot) {
    var timestamps =
        jdbc.queryForList(
            "SELECT last_success_at FROM risk_source WHERE id=? AND active AND revision=? FOR UPDATE",
            Timestamp.class,
            source, revision);
    if (timestamps.isEmpty()) return;
    var last = timestamps.get(0);
    if (!Objects.equals(cursor, last == null ? null : last.toInstant())
        || last != null && !started.isAfter(last.toInstant())) return;
    var rows = snapshot.items();
    if (snapshot.hasMoreDeals()) {
      engine.collect(source, snapshot.events(), false);
      var completedAt = Timestamp.from(Instant.now());
      jdbc.update(
          "UPDATE risk_source SET deal_cursor=?,last_success_at=?,last_error=NULL WHERE id=?",
          snapshot.cursor().toString(),
          completedAt,
          source);
      return;
    }
    var previousTime =
        jdbc.queryForObject(
            "SELECT source_as_of FROM risk_source WHERE id=?", Timestamp.class, source);
    if (snapshot.cursor().path("managerCatalog").asBoolean() && previousTime != null
        && snapshot.asOf().isBefore(previousTime.toInstant()))
      throw new IllegalStateException("Manager snapshot time regressed");
    var events = new ArrayList<>(snapshot.events());
    Set<String> pending =
        new HashSet<>(
            jdbc.queryForList(
                "SELECT item_key FROM engine_inventory WHERE source_id=? AND kind='pending'",
                String.class,
                source));
    for (var row : rows)
      if (row.kind().equals("pending") && !pending.contains(row.key())) events.add(row.data());
    if (source == 103
        && snapshot.cursor().hasNonNull("_dayStart")
        && (snapshot.inventoryChanged()
            || previousTime == null
            || snapshot.asOf().isAfter(previousTime.toInstant()))) {
      var marks = new ArrayList<Object[]>();
      for (var item : rows) {
        var row = item.data();
        if (!row.hasNonNull("openingQuoteUtc") || !row.path("profit").isNumber()) continue;
        marks.add(
            new Object[] {
              source,
              Timestamp.from(Instant.parse(snapshot.cursor().path("_dayStart").asText())),
              item.login() + "|" + row.path("positionId").asText(),
              row.path("lots").decimalValue(),
              row.path("profit").decimalValue(),
              Timestamp.from(Instant.parse(row.path("openingQuoteUtc").asText()))
            });
      }
      jdbc.batchUpdate(
          """
INSERT INTO mt5_opening_valuation(source_id,day_start,position_key,lots,profit_usd,quote_at)
VALUES(?,?,?,?,?,?) ON DUPLICATE KEY UPDATE position_key=VALUES(position_key)
""",
          marks);
    }
    engine.collect(source, events, cursor == null);
    if (snapshot.inventoryChanged() || !events.isEmpty())
      engine.replaceSnapshotInventory(source, rows);
    var catalog = rows.stream().filter(item -> item.kind().equals("symbol")).toList();
    if (snapshot.cursor().path("managerCatalog").asBoolean() || !catalog.isEmpty()) {
      jdbc.update("DELETE FROM source_snapshot WHERE source_id=? AND kind='symbol'", source);
      jdbc.batchUpdate("INSERT INTO source_snapshot(source_id,kind,item_key,symbol,payload) VALUES(?,'symbol',?,?,?)",
          catalog.stream().map(item -> new Object[] {source, item.key(), item.symbol(), item.data().toString()}).toList());
    }
    boolean advanced = previousTime == null || snapshot.asOf().isAfter(previousTime.toInstant());
    if (advanced && !snapshot.asOf().equals(Instant.EPOCH)) {
      engine.recordSnapshotAccounts(source, rows, snapshot.asOf());
    }
    // A new rule can become due on a quiet feed. Its clock stays at the broker snapshot time.
    if (previousTime != null && !snapshot.asOf().equals(Instant.EPOCH))
      engine.tick(source, snapshot.asOf(), snapshot.cursor());
    var completedAt = Timestamp.from(Instant.now());
    jdbc.update(
        "UPDATE risk_source SET deal_cursor=?,source_as_of=?,last_success_at=?,last_error=NULL"
            + " WHERE id=?",
        snapshot.cursor().toString(),
        advanced && !snapshot.asOf().equals(Instant.EPOCH)
            ? Timestamp.from(snapshot.asOf())
            : previousTime,
        completedAt,
        source);
  }
}
