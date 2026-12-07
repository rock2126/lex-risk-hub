package com.mt5.lex.risk.engine;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

class SymbolPathScopeTest {
  @Test
  void brokerPathAndSymbolExclusionsApplyTogether() {
    var json = new ObjectMapper();
    var rule = json.createObjectNode();
    var scope = rule.putArray("scopeSymbols");
    scope.add("Forex\\*");
    var input =
        json.createObjectNode()
            .put("eventId", "tick")
            .put("kind", "tick")
            .put("symbol", "EURUSD")
            .put("symbolPath", "Forex\\Majors\\EURUSD")
            .put("bid", 1)
            .put("ask", 1.1)
            .put("timeUtc", "2026-12-01T01:00:00Z");
    var event = MarketEvent.from(input);
    assertTrue(RuleScope.matches(rule, event, false));
    scope.add("!EURUSD");
    assertFalse(RuleScope.matches(rule, event, false));
  }
}
