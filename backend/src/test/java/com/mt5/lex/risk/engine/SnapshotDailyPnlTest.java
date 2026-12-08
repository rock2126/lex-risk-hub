package com.mt5.lex.risk.engine;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.junit.jupiter.api.Test;

class SnapshotDailyPnlTest {
  final ObjectMapper mapper = new ObjectMapper();
  final Instant day = Instant.parse("2026-12-08T00:00:00Z");

  MarketEvent trade(String kind, String key, String symbol, double lots, double profit) {
    var data =
        mapper
            .createObjectNode()
            .put("kind", kind)
            .put("eventId", key + kind)
            .put("positionId", key)
            .put("login", "1")
            .put("timeUtc", day.plusSeconds(10).toString())
            .put("symbol", symbol)
            .put("side", "buy")
            .put("lots", lots)
            .put("profitUsd", profit);
    return MarketEvent.from(data);
  }

  SnapshotDailyPnl.Result run(
      List<MarketEvent> history,
      List<MarketEvent> positions,
      Map<String, SnapshotDailyPnl.Opening> marks) {
    var rule = mapper.createObjectNode();
    rule.putObject("params")
        .put("mode", "full")
        .put("caliber", "company")
        .put("upperPnl", 0)
        .put("lowerPnl", 0);
    var clock =
        new MarketEvent("clock", "clock", day.plusSeconds(60), "", "", mapper.createObjectNode());
    return SnapshotDailyPnl.evaluate(
        new RuleWindow(rule, history, positions, clock), day, marks, Map.of());
  }

  @Test
  void partialAndFullExitsDeductOpeningProfitOnce() {
    var exit = trade("close", "p", "EUR", 0.5, 30);
    var rest = trade("position", "p", "EUR", 0.5, 40);
    var marks = Map.of("1|p", new SnapshotDailyPnl.Opening(BigDecimal.ONE, 50));
    assertEquals(-20, run(List.of(exit), List.of(rest), marks).hits().get(0).value());
    assertEquals(
        -10,
        run(List.of(trade("close", "p", "EUR", 1, 60)), List.of(), marks).hits().get(0).value());
  }

  @Test
  void intradayPositionsCanBeEvaluatedAlongsideUnknownOvernightPositions() {
    var open = trade("open", "p", "EUR", 1, 0);
    var rest = trade("position", "p", "EUR", 1, 25);
    var unknown = trade("close", "old", "GBP", 1, 100);
    var result = run(List.of(open, unknown), List.of(rest), Map.of());
    assertEquals(Set.of("GBP"), result.missing());
    assertEquals(Set.of("EUR"), result.covered());
    assertEquals(-25, result.hits().get(0).value());
  }
}
