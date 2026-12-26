package com.mt5.lex.risk.source;

import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.engine.RiskEngine;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Catch up the historical baseline independently of polling new fills. A page and its cursor commit
 * together.
 */
@Component
public class Mt5HistoryImport {
  private final Mt5SnapshotDatabase source;
  private final Mt5SqlAdapter adapter;
  private final JdbcTemplate risk;
  private final JsonValues json;
  private final RiskEngine engine;
  private final TransactionTemplate tx;

  public Mt5HistoryImport(
      Mt5SnapshotDatabase source,
      Mt5SqlAdapter adapter,
      JdbcTemplate risk,
      JsonValues json,
      RiskEngine engine,
      TransactionTemplate tx) {
    this.source = source;
    this.adapter = adapter;
    this.risk = risk;
    this.json = json;
    this.engine = engine;
    this.tx = tx;
  }

  private record Cursor(String table, BigDecimal after, BigDecimal through) {}

  @Scheduled(initialDelay = 15000, fixedDelay = 3000)
  public void importPage() {
    var baseline =
        risk.query(
            """
            SELECT deal_cursor,revision FROM risk_source WHERE id=103 AND active AND deal_cursor IS NOT NULL
            AND (EXISTS(SELECT 1 FROM live_rule_template WHERE source_id=103)
              OR EXISTS(SELECT 1 FROM risk_rule WHERE source_id=103 AND rule_type=74 AND enabled))
            """,
            (rs, row) -> new Baseline(rs.getString(1), rs.getLong(2)));
    if (baseline.isEmpty()) return;
    long revision = baseline.get(0).revision();
    if (!source.readyFor(revision)) return;
    var cursor = json.parse(baseline.get(0).cursor());
    // Only capture the high-water mark once. The live collector owns all later fills.
    var known = risk.queryForList("SELECT partition_name FROM mt5_history_cursor", String.class);
    cursor
        .properties()
        .forEach(
            e -> {
              if (e.getKey().matches("mt5_deals_[0-9]{4}") && !known.contains(e.getKey()))
                risk.update(
                    "INSERT INTO mt5_history_cursor(partition_name,through_deal) VALUES(?,?) ON"
                        + " DUPLICATE KEY UPDATE partition_name=partition_name",
                    e.getKey(),
                    new BigDecimal(e.getValue().asText()));
            });
    var next =
        risk.query(
            "SELECT partition_name,last_deal,through_deal FROM mt5_history_cursor WHERE NOT"
                + " complete ORDER BY partition_name LIMIT 1",
            (rs, i) -> new Cursor(rs.getString(1), rs.getBigDecimal(2), rs.getBigDecimal(3)));
    if (next.isEmpty()) {
      reconcile(baseline.get(0));
      return;
    }
    var batch = next.get(0);
    var rows =
        source.read(conn -> Mt5SqlAdapter.dealPage(conn, batch.table, batch.after, batch.through));
    if (rows.isEmpty())
      throw new IllegalStateException(
          "Historical partition no longer contains the captured high-water mark");
    var events = new ArrayList<ObjectNode>();
    for (var row : rows) adapter.deal(row, events);
    var last = new BigDecimal(rows.get(rows.size() - 1).get("ticket").toString());
    tx.executeWithoutResult(
        status -> {
          if (risk.queryForList(
              "SELECT id FROM risk_source WHERE id=103 AND active AND revision=? FOR UPDATE",
              Long.class, revision).isEmpty()) return;
          int claimed =
              risk.update(
                  "UPDATE mt5_history_cursor SET last_deal=?,complete=? WHERE partition_name=? AND"
                      + " last_deal=? AND NOT complete",
                  last,
                  last.compareTo(batch.through) == 0,
                  batch.table,
                  batch.after);
          if (claimed == 1) engine.importHistory(103, events);
        });
  }

  private record Page(BigDecimal last, List<ObjectNode> events) {}

  // Same projections and decimal scale as Mt5Tables.DEAL_FIELDS. A reversal can have
  // either leg independently, and zero-volume trades produce no observations.
  static Set<String> expectedIds(Map<String, Object> row) {
    String id = "deal:" + row.get("ticket");
    int action = ((Number) row.get("action")).intValue();
    if (action > 1) return action == 2 ? Set.of(id) : Set.of();
    int entry = ((Number) row.get("entryType")).intValue();
    if (entry < 0 || entry > 3) throw new IllegalArgumentException("Unsupported MT5 deal entry");
    var lots = new BigDecimal(row.get("lots").toString());
    var closed = entry == 2 ? new BigDecimal(row.get("closedLots").toString()) : lots;
    var ids = new HashSet<String>();
    if (closed.signum() > 0) ids.add(id);
    if (lots.compareTo(closed) > 0) ids.add(id + ":in");
    return ids;
  }

  private Page readMissing(java.sql.Connection conn, Scan scan, BigDecimal fence)
      throws java.sql.SQLException {
    // Avoid the joins, metadata query and payload decoding on complete pages.
    var keys = Mt5SnapshotDatabase.rows(conn,
        "SELECT CAST(Deal AS CHAR) ticket, Action action, Entry entryType,"
            + " VolumeExt/100000000 lots, VolumeClosedExt/100000000 closedLots FROM " + scan.table
            + " WHERE Deal>? AND Deal<=? ORDER BY Deal LIMIT 1000", scan.after, fence);
    if (keys.isEmpty()) throw new IllegalStateException("Missing historical reconciliation fence");
    var last = new BigDecimal(keys.get(keys.size() - 1).get("ticket").toString());
    var missing = new HashSet<String>();
    for (var key : keys) missing.addAll(expectedIds(key));
    if (missing.isEmpty()) return new Page(last, List.of());
    String placeholders = String.join(",", Collections.nCopies(missing.size(), "?"));
    missing.removeAll(risk.queryForList(
        "SELECT event_id FROM live_observation WHERE source_id=103 AND event_id IN ("
            + placeholders + ")", String.class, missing.toArray()));
    if (missing.isEmpty()) return new Page(last, List.of());
    var events = new ArrayList<ObjectNode>();
    // Read details in the same repeatable-read snapshot. Both legs commit together.
    for (var row : Mt5SqlAdapter.dealPage(conn, scan.table, scan.after, last)) {
      if (!Collections.disjoint(expectedIds(row), missing)) adapter.deal(row, events);
    }
    events.removeIf(event -> !missing.remove(event.required("eventId").asText()));
    if (!missing.isEmpty()) throw new IllegalStateException("Incomplete MT5 history detail page");
    return new Page(last, events);
  }

  private record Scan(String table, BigDecimal after, BigDecimal through, long version) {}

  // One bounded page per tick, oldest scan first. Freeze each pass at a committed live cursor.
  // Do not rewind the live collector or turn a completed historical baseline back into a backlog.
  private void reconcile(Baseline baseline) {
    // Cluster-wide rate limit, claimed before opening an upstream connection. A crash
    // consumes one slot only. The page version below still guards slow concurrent readers.
    if (risk.update("""
        UPDATE risk_source SET history_scan_due=UTC_TIMESTAMP(6) + INTERVAL 9 SECOND
        WHERE id=103 AND active AND revision=?
          AND (history_scan_due IS NULL OR history_scan_due<=UTC_TIMESTAMP(6))
        """, baseline.revision()) != 1) return;
    var scans = risk.query("""
        SELECT partition_name,scan_after,scan_through,scan_version FROM mt5_history_cursor
        WHERE complete ORDER BY scan_attempt,partition_name
        """, (rs, i) -> new Scan(rs.getString(1), rs.getBigDecimal(2), rs.getBigDecimal(3), rs.getLong(4)));
    var cursor = json.parse(baseline.cursor());
    for (var scan : scans) {
      if (!scan.table.matches("mt5_deals_[0-9]{4}") || !cursor.hasNonNull(scan.table)) continue;
      var live = new BigDecimal(cursor.get(scan.table).asText());
      var fence = scan.after.signum() == 0 ? live : scan.through;
      if (fence.signum() <= 0 || fence.compareTo(live) > 0) continue;
      // Rotate even on failure. A new partition starting at version zero must not
      // monopolize all slots until it catches up with years of earlier scans.
      if (risk.update("""
          UPDATE mt5_history_cursor SET scan_attempt=UTC_TIMESTAMP(6)
          WHERE partition_name=? AND complete AND scan_version=?
          """, scan.table, scan.version) != 1) return;
      var page = source.read(conn -> readMissing(conn, scan, fence));
      tx.executeWithoutResult(status -> {
        if (risk.queryForList(
            "SELECT id FROM risk_source WHERE id=103 AND active AND revision=? FOR UPDATE",
            Long.class, baseline.revision()).isEmpty()) return;
        int claimed = risk.update("""
            UPDATE mt5_history_cursor SET scan_after=?,scan_through=?,scan_version=scan_version+1
            WHERE partition_name=? AND complete AND scan_version=?
            """, page.last.compareTo(fence) == 0 ? BigDecimal.ZERO : page.last, fence, scan.table, scan.version);
        if (claimed == 1 && !page.events.isEmpty()) engine.importHistory(103, page.events);
      });
      return;
    }
  }

  private record Baseline(String cursor, long revision) {}
}
