package com.mt5.lex.risk.engine;

import java.time.Duration;
import java.time.Instant;

final class QuoteComparison {
  static boolean comparable(
      MarketEvent primary, MarketEvent reference, Instant now, int maxAge, int maxSkew) {
    if (!primary.symbol().equals(reference.symbol())
        || primary.text("quoteCurrency").isBlank()
        || !primary.text("quoteCurrency").equals(reference.text("quoteCurrency"))) return false;
    for (var event : new MarketEvent[] {primary, reference}) {
      var received = Instant.parse(event.text("receivedUtc"));
      if (received.isBefore(now.minusSeconds(maxAge))
          || received.isAfter(now)
          || event.time().isBefore(now.minusSeconds(maxAge))
          || event.time().isAfter(now.plusSeconds(1))) return false;
    }
    return Duration.between(primary.time(), reference.time())
            .abs()
            .compareTo(Duration.ofMillis(maxSkew))
        <= 0;
  }

  static double mid(MarketEvent quote) {
    return (quote.number("bid") + quote.number("ask")) / 2;
  }

  static double deviationBps(MarketEvent primary, MarketEvent reference) {
    return (mid(primary) - mid(reference)) / mid(reference) * 10000;
  }
}
