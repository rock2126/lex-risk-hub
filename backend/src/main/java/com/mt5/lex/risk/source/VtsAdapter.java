package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.*;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class VtsAdapter implements SourceAdapter {
  private final Environment env;
  private final SourceHttp http;
  private final ObjectMapper mapper;
  private final VtsTradingReader trades;

  public VtsAdapter(
      Environment env, SourceHttp http, ObjectMapper mapper, VtsTradingReader trades) {
    this.env = env;
    this.http = http;
    this.mapper = mapper;
    this.trades = trades;
  }

  public long sourceId() {
    return 102;
  }

  public boolean configured() {
    return trades.configured() || !env.getProperty("risk.runtime.vts-url", "").isBlank();
  }

  public Snapshot read(java.time.Instant through, java.time.Instant previous) {
    var rows = new ArrayList<Item>();
    if (!env.getProperty("risk.runtime.vts-url", "").isBlank()) {
      readMap("crossHighAccount", "cross-margin", rows);
      readMap("isolatedHighBagOrder", "isolated-margin", rows);
    }
    var events = new ArrayList<com.fasterxml.jackson.databind.node.ObjectNode>();
    var lastTrade = trades.read(through, previous, rows, events);
    return new Snapshot(rows, events, null, lastTrade, false, true);
  }

  private void readMap(String endpoint, String kind, List<Item> rows) {
    var response =
        http.read(
            env.getRequiredProperty("risk.runtime.vts-url"),
            "/listenerFeign/highRisk/" + endpoint,
            env.getProperty("risk.runtime.vts-token", ""),
            null);
    var map = response.path("data");
    if (!response.path("success").asBoolean(false) || !map.isObject())
      throw new IllegalStateException("VTS risk map unavailable");
    map.fields()
        .forEachRemaining(
            entry -> {
              if (!entry.getKey().matches("[0-9]{1,20}") || !entry.getValue().isNumber())
                throw new IllegalStateException("Invalid VTS margin record");
              boolean account = kind.equals("cross-margin");
              var row =
                  mapper
                      .createObjectNode()
                      .put(account ? "login" : "positionId", entry.getKey())
                      .put("marginLevel", entry.getValue().decimalValue());
              rows.add(new Item(kind, entry.getKey(), account ? entry.getKey() : null, null, row));
            });
  }
}
