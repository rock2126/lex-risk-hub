package com.mt5.lex.risk.reports;

import java.util.*;

final class ReportSymbol {
  private static final Set<String> FX =
      Set.of(
          "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNH", "CNY", "HKD", "SGD", "ZAR",
          "MXN", "NOK", "SEK", "TRY", "PLN", "DKK", "HUF", "CZK", "RUB");
  private static final Set<String> CRYPTO =
      Set.of("BTC", "ETH", "LTC", "XRP", "BCH", "SOL", "ADA", "DOT", "DOG");
  private static final Set<String> METALS = Set.of("XAU", "XAG", "XPT", "XPD");
  private static final Set<String> ENERGY = Set.of("XTI", "XBR", "WTI");

  private ReportSymbol() {}

  static List<String> currencies(String symbol, String profitCurrency) {
    String upper = symbol.toUpperCase(Locale.ROOT);
    String alpha = upper.replaceAll("[^A-Z]", "");
    if (!upper.matches(".*[0-9].*") && alpha.length() >= 6)
      return List.of(alpha.substring(0, 3), alpha.substring(3, 6));
    return profitCurrency == null ? List.of() : List.of(profitCurrency.toUpperCase(Locale.ROOT));
  }

  static String category(String symbol) {
    if (symbol.isEmpty()) return "Other";
    if (symbol.matches(".*[0-9].*")) return "Index";
    String alpha = symbol.toUpperCase(Locale.ROOT).replaceAll("[^A-Z]", "");
    String base = alpha.substring(0, Math.min(3, alpha.length()));
    String quote = alpha.length() > 3 ? alpha.substring(3, Math.min(6, alpha.length())) : "";
    if (CRYPTO.contains(base) || CRYPTO.contains(quote)) return "Crypto";
    if (METALS.contains(base) || METALS.contains(quote)) return "Metal";
    if (ENERGY.contains(base) || ENERGY.contains(quote)) return "Energy";
    return FX.contains(base) && FX.contains(quote) ? "FX" : "Stock";
  }
}
