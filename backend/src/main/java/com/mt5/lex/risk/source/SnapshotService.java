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
  private final com.mt5.lex.risk.JsonValues json;
  private final VtsTradingReader tradingReader;

  public SnapshotService(
      JdbcTemplate jdbc,
      com.mt5.lex.risk.engine.RiskEngine engine,
      com.mt5.lex.risk.JsonValues json,
      VtsTradingReader tradingReader) {
    this.tradingReader = tradingReader;
    this.jdbc = jdbc;
    this.engine = engine;
    this.json = json;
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
    if (source == 103 && snapshot.hasMoreDeals()) {
      engine.collect(source, snapshot.events(), false);
      jdbc.update(
          "UPDATE risk_source SET deal_cursor=?,last_success_at=?,last_error=NULL WHERE id=?",
          snapshot.cursor().toString(),
          Timestamp.from(started),
          source);
      return;
    }
    if (source == 103) {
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
        engine.tick(source, snapshot.asOf());
      jdbc.update(
          "UPDATE risk_source SET deal_cursor=?,source_as_of=?,last_success_at=?,last_error=NULL"
              + " WHERE id=?",
          snapshot.cursor().toString(),
          advanced && !snapshot.asOf().equals(Instant.EPOCH)
              ? Timestamp.from(snapshot.asOf())
              : previousTime,
          Timestamp.from(started),
          source);
      return;
    }
    if (source == 101
        || !snapshot.events().isEmpty()
        || source == 102 && tradingReader.configured()) {
      var events = new ArrayList<>(snapshot.events());
      // An absent position is meaningful only after every account snapshot was read successfully.
      var keys = new HashSet<String>();
      rows.stream().filter(r -> r.kind().equals("position")).forEach(r -> keys.add(r.key()));
      jdbc.query(
          "SELECT item_key,payload FROM source_snapshot WHERE source_id=? AND kind='position'",
          (org.springframework.jdbc.core.RowCallbackHandler)
              rs -> {
                if (!keys.contains(rs.getString(1))) {
                  var old =
                      (com.fasterxml.jackson.databind.node.ObjectNode) json.parse(rs.getString(2));
                  old.put("kind", "position")
                      .put("lots", 0)
                      .put("timeUtc", started.toString())
                      .put("eventId", "gone:" + rs.getString(1) + ":" + started);
                  events.add(old);
                }
              },
          source);
      engine.collect(source, events, cursor == null);
      if (source == 102 && tradingReader.configured())
        engine.replaceSnapshotInventory(source, rows);
      engine.tick(source, started);
    }
    Set<String> previous =
        new HashSet<>(
            jdbc.queryForList(
                "SELECT CONCAT(kind,':',item_key) FROM source_snapshot WHERE source_id=?",
                String.class,
                source));
    jdbc.update("DELETE FROM source_snapshot WHERE source_id=?", source);
    jdbc.batchUpdate(
        "INSERT INTO source_snapshot(source_id,kind,item_key,account_login,symbol,payload)"
            + " VALUES(?,?,?,?,?,?)",
        rows,
        500,
        (ps, item) -> {
          ps.setLong(1, source);
          ps.setString(2, item.kind());
          ps.setString(3, item.key());
          ps.setString(4, item.login());
          ps.setString(5, item.symbol());
          ps.setString(6, item.data().toString());
        });
    for (var item : rows) {
      if (source == 102
          && item.kind().endsWith("-margin")
          && !previous.contains(item.kind() + ":" + item.key())) {
        String summary =
            (item.kind().equals("cross-margin") ? "VTS 全仓账户 " : "VTS 逐仓持仓 ")
                + item.key()
                + " 保证金比例 "
                + item.data().path("marginLevel").asText()
                + "%";
        jdbc.update(
            """
INSERT INTO risk_alert(source_id,status,priority,summary,account_login,occurred_at,detail,data_mode)
VALUES(?,'pending','high',?,?,?,?,'LIVE')
""",
            source,
            summary,
            item.login(),
            Timestamp.from(started),
            item.data().toString());
      }
    }
    jdbc.update(
        "UPDATE risk_source SET source_as_of=?,last_success_at=?,last_error=NULL WHERE id=?",
        snapshot.asOf() == null ? null : Timestamp.from(snapshot.asOf()),
        Timestamp.from(started),
        source);
  }
}
