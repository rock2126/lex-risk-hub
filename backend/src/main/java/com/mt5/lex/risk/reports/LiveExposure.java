package com.mt5.lex.risk.reports;

import tools.jackson.databind.node.JsonNodeFactory;
import tools.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.*;
import java.util.stream.Collectors;

/** Aggregate the same position rows and core-symbol mapping shown by the Live dealer report. */
final class LiveExposure {
  record Limit(BigDecimal amount, long revision) {}

  private LiveExposure() {}

  static List<ObjectNode> rows(List<Map<String, Object>> positions, Map<String, Limit> limits) {
    var groups = group(positions, "coreSymbol");
    // Leave a configured limit editable even after the last position closes.
    limits.forEach((core, limit) -> {
      if (limit.amount() != null) groups.putIfAbsent(core, List.of());
    });
    var result = new ArrayList<ObjectNode>();
    groups.forEach((core, rows) -> {
      var limit = limits.getOrDefault(core, new Limit(null, 0));
      var row = aggregate(rows).put("core", core).put("revision", limit.revision())
          .put("limitSource", limit.amount() == null ? "none" : "sym")
          .put("limitUsd", limit.amount());
      var variants = row.putArray("variants");
      group(rows, "symbol").forEach((symbol, trades) -> {
        var variant = aggregate(trades).put("symbol", symbol);
        var servers = variant.putArray("servers");
        group(trades, "server").forEach((server, perServer) ->
            servers.add(aggregate(perServer).put("server", server)));
        variants.add(variant);
      });
      if (!row.hasNonNull("netUsd")) {
        row.putNull("absUsd").putNull("utilisationPct").put("status", "unavailable");
      } else {
        BigDecimal absolute = row.get("netUsd").decimalValue().abs();
        row.put("absUsd", absolute);
        if (limit.amount() == null) {
          row.putNull("utilisationPct").put("status", "unset");
        } else {
          row.put("utilisationPct", absolute.movePointRight(2).divide(limit.amount(), 1, RoundingMode.HALF_UP));
          row.put("status", ExposureLimits.status(absolute, limit.amount()));
        }
      }
      result.add(row);
    });
    return result;
  }

  private static Map<String, List<Map<String, Object>>> group(
      List<Map<String, Object>> rows, String key) {
    return rows.stream().collect(Collectors.groupingBy(
        row -> row.get(key).toString(), TreeMap::new, Collectors.toList()));
  }

  private static ObjectNode aggregate(List<Map<String, Object>> rows) {
    BigDecimal lots = BigDecimal.ZERO;
    BigDecimal net = BigDecimal.ZERO;
    boolean available = true;
    Set<String> logins = new HashSet<>();
    for (var row : rows) {
      boolean buy = "buy".equals(row.get("side"));
      logins.add(row.get("login").toString());
      var volume = new BigDecimal(row.get("lots").toString());
      lots = lots.add(buy ? volume : volume.negate());
      var amount = row.get("notionalUsd");
      if (amount == null) {
        available = false;
      } else {
        var usd = new BigDecimal(amount.toString());
        if (usd.signum() <= 0 && volume.signum() > 0) available = false;
        net = net.add(buy ? usd : usd.negate());
      }
    }
    return JsonNodeFactory.instance.objectNode().put("netLots", lots)
        .put("logins", logins.size()).put("netUsd", available ? net : null);
  }
}
