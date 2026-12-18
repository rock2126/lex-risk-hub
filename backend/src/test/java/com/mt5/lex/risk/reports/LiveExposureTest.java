package com.mt5.lex.risk.reports;

import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import java.util.*;
import org.junit.jupiter.api.Test;

class LiveExposureTest {
  private Map<String, Object> position(String symbol, String side, Number usd) {
    var trade = new HashMap<String, Object>();
    trade.put("server", "Test");
    trade.put("login", "7");
    trade.put("symbol", symbol);
    trade.put("coreSymbol", "EURUSD");
    trade.put("side", side);
    trade.put("lots", 1);
    trade.put("notionalUsd", usd);
    return trade;
  }

  @Test
  void comparesUnroundedAbsoluteNetAndCountsEachLoginOnce() {
    var limits = Map.of("EURUSD", new LiveExposure.Limit(new BigDecimal("100"), 4));
    var rows = List.of(position("EURUSD", "sell", 150), position("EURUSD.m", "buy", 60));
    var net = LiveExposure.rows(rows, limits).get(0);
    assertEquals(1, net.path("logins").asInt());
    assertEquals(-90, net.path("netUsd").asInt());
    assertEquals(90, net.path("utilisationPct").asInt());
    assertEquals("warn", net.path("status").asText());
    assertEquals(2, net.path("variants").size());
    assertEquals("ok", ExposureLimits.status(new BigDecimal("89.999"), new BigDecimal("100")));
    assertEquals("breach", ExposureLimits.status(new BigDecimal("100"), new BigDecimal("100")));
    assertEquals(4, LiveExposure.rows(List.of(), limits).get(0).get("revision").asInt());
  }

  @Test
  void missingConversionDoesNotAppearAsZeroOrNormal() {
    var rows = List.of(position("EURUSD", "sell", 150), position("EURUSD.m", "buy", null));
    var net = LiveExposure.rows(rows, Map.of()).get(0);
    assertEquals("unavailable", net.path("status").asText());
    assertTrue(net.get("netUsd").isNull());
    assertTrue(net.get("utilisationPct").isNull());
  }
}
