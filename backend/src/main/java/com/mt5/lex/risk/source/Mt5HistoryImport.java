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
    if (next.isEmpty()) return;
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

  private record Baseline(String cursor, long revision) {}
}
