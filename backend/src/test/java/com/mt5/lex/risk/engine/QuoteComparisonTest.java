package com.mt5.lex.risk.engine;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class QuoteComparisonTest {
  private final Instant now = Instant.parse("2026-12-08T10:00:00Z");

  private MarketEvent quote(String symbol, String currency, int ageMs, double mid) {
    var time = now.minusMillis(ageMs);
    var data =
        JsonNodeFactory.instance
            .objectNode()
            .put("eventId", "tick")
            .put("kind", "tick")
            .put("symbol", symbol)
            .put("timeUtc", time.toString())
            .put("receivedUtc", time.toString())
            .put("quoteCurrency", currency)
            .put("bid", mid - 0.01)
            .put("ask", mid + 0.01);
    return MarketEvent.from(data);
  }

  @Test
  void comparesMidpointsWithReferenceAsDenominator() {
    var primary = quote("X", "USD", 100, 100.1);
    var ref = quote("X", "USD", 2100, 100);
    assertTrue(QuoteComparison.comparable(primary, ref, now, 5, 2000));
    assertEquals(10, QuoteComparison.deviationBps(primary, ref), 1e-9);
    assertFalse(QuoteComparison.comparable(primary, quote("X", "USD", 2101, 100), now, 5, 2000));
    assertFalse(QuoteComparison.comparable(primary, quote("X", "EUR", 100, 100), now, 5, 2000));
    assertFalse(QuoteComparison.comparable(primary, quote("Y", "USD", 100, 100), now, 5, 2000));
    assertFalse(QuoteComparison.comparable(primary, ref, now.plusSeconds(6), 5, 2000));
  }
}
