package com.mt5.lex.risk.engine;

import static com.mt5.lex.risk.engine.RuleWindow.*;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;

/** Recover opening volume by reversing today's fills, including closes and netting reversals. */
final class SnapshotDailyPnl {
  record Opening(BigDecimal lots, double profit) {}

  record Result(List<Hit> hits, Set<String> covered, Set<String> missing) {}

  static Result evaluate(RuleWindow w, Instant start, Map<String, Opening> marks) {
    var rows = new ArrayList<>(w.positions());
    for (var e : w.scopedHistory()) {
      if (!e.time().isBefore(start)
          && !e.time().isAfter(w.event().time())
          && (e.open() || e.kind().equals("close"))) rows.add(e);
    }
    boolean full = w.option("mode").equals("full");
    var covered = new TreeSet<String>();
    var missing = new TreeSet<String>();
    var hits = new ArrayList<Hit>();
    for (var symbol : group(rows, MarketEvent::symbol).entrySet()) {
      var openingVolume = new HashMap<String, BigDecimal>();
      double pnl = 0;
      for (var row : symbol.getValue()) {
        boolean position = row.kind().equals("position");
        if (row.kind().equals("close") || full && position) pnl += row.number("profitUsd");
        // Close events carry the original position side. Position IDs are server scoped.
        BigDecimal lots =
            row.data().required("lots").decimalValue().multiply(BigDecimal.valueOf(row.sign()));
        if (row.open()) lots = lots.negate();
        openingVolume.merge(row.login() + "|" + row.text("positionId"), lots, BigDecimal::add);
      }
      if (full) {
        for (var entry : openingVolume.entrySet()) {
          if (entry.getValue().signum() == 0) continue;
          var mark = marks.get(entry.getKey());
          if (mark == null || mark.lots().compareTo(entry.getValue().abs()) != 0) {
            missing.add(symbol.getKey());
            break;
          }
          pnl -= mark.profit();
        }
      }
      if (!Double.isFinite(pnl)) missing.add(symbol.getKey());
      if (missing.contains(symbol.getKey())) continue;
      covered.add(symbol.getKey());
      if (w.option("caliber").equals("company")) pnl = -pnl;
      if (pnl >= w.threshold("upperPnl") || pnl <= w.threshold("lowerPnl"))
        hit(hits, symbol.getKey(), pnl, symbol.getValue().get(0), "日内盈亏 USD");
    }
    return new Result(hits, covered, missing);
  }
}
