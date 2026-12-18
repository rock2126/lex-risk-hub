package com.mt5.lex.risk.source;

import tools.jackson.databind.node.ObjectNode;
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
      boolean inventoryChanged) {}

  long sourceId();

  boolean configured();

  /** Verify that this reader is bound to the revision captured before the external read. */
  default boolean readyFor(long revision) {
    return configured();
  }

  Snapshot read(Instant through, Instant previous);
}
