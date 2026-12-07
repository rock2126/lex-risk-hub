package com.mt5.lex.risk.engine;

import com.fasterxml.jackson.databind.JsonNode;
import com.mt5.lex.risk.SymbolMask;
import java.util.*;

final class RuleScope {
  static boolean matches(JsonNode rule, MarketEvent event, boolean account) {
    return matches(event.login(), rule.path("scopeLogins"), true)
        && matches(event.text("group"), rule.path("scopeGroups"), false)
        && matches(event.text("currency"), rule.path("scopeCurrencies"), true)
        && (account
            || matches(event.symbol(), rule.path("scopeSymbols"), false, event.text("symbolPath")));
  }

  static boolean matches(String value, JsonNode patterns, boolean exact) {
    return matches(value, patterns, exact, "");
  }

  private static boolean matches(
      String value, JsonNode patterns, boolean exact, String symbolPath) {
    List<String> items = new ArrayList<>();
    patterns.forEach(n -> items.add(n.asText()));
    return matches(value, items, exact, symbolPath);
  }

  static boolean matches(String value, List<String> patterns, boolean exact) {
    return matches(value, patterns, exact, "");
  }

  private static boolean matches(
      String value, List<String> patterns, boolean exact, String symbolPath) {
    if (patterns.isEmpty()) return true;
    if (value.isEmpty()) return false;
    boolean positive = false, accepted = false;
    for (String pattern : patterns) {
      boolean exclude = pattern.startsWith("!");
      String token = exclude ? pattern.substring(1) : pattern;
      boolean matched =
          exact
              ? token.equalsIgnoreCase(value)
              : wildcard(value, token) || !symbolPath.isEmpty() && wildcard(symbolPath, token);
      if (exclude && matched) return false;
      if (!exclude) {
        positive = true;
        accepted |= matched;
      }
    }
    return !positive || accepted;
  }

  static boolean wildcard(String value, String pattern) {
    return SymbolMask.matches(value, pattern);
  }
}
