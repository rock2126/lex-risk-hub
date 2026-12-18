package com.mt5.lex.risk.source;

import tools.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;

/** Both MT5 readers express RateProfit in the account currency per profit-currency unit. */
final class Mt5Amounts {
  private Mt5Amounts() {}

  private static BigDecimal usdRate(ObjectNode event) {
    BigDecimal rate = event.path("profitRate").decimalValue();
    return switch (event.path("currency").asText()) {
      case "USD" -> rate;
      case "USC" -> rate.movePointLeft(2);
      default -> BigDecimal.ZERO;
    };
  }

  static void position(ObjectNode event) {
    notional(event, "priceOpen");
    var rate = usdRate(event);
    var price = event.path("priceCurrent").decimalValue();
    String base = event.path("baseCurrency").asText(), quote = event.path("quoteCurrency").asText();
    if (rate.signum() <= 0 || price.signum() <= 0 || base.isBlank() || quote.isBlank()) return;
    var rates = event.putObject("exposureRates");
    rates.put(quote, rate);
    rates.put(base, price.multiply(rate));
  }

  static void notional(ObjectNode event, String priceField) {
    var rate = usdRate(event);
    var units = event.path("unitsPerLot").decimalValue();
    var price = event.path(priceField).decimalValue();
    if (rate.signum() <= 0 || units.signum() <= 0 || price.signum() <= 0) return;
    event.put("notionalUsd",
        event.path("lots").decimalValue().multiply(units).multiply(price).multiply(rate).abs());
  }
}
