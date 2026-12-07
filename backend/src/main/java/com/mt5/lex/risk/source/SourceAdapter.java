package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.Instant;
import java.util.List;

public interface SourceAdapter {
  record Item(String kind, String key, String login, String symbol, ObjectNode data) {}

  record Snapshot(
      List<Item> items,
      List<ObjectNode> events,
      ObjectNode cursor,
      Instant asOf,
      boolean hasMoreDeals,
      boolean inventoryChanged) {
    public Snapshot(List<Item> items, List<ObjectNode> events) {
      this(items, events, null, null, false, true);
    }
  }

  long sourceId();

  boolean configured();

  Snapshot read(Instant through, Instant previous);
}
