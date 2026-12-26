package com.mt5.lex.risk.engine;

import static org.junit.jupiter.api.Assertions.*;

import tools.jackson.databind.*;
import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.SymbolCategories;
import java.util.*;
import java.util.stream.Stream;
import org.junit.jupiter.api.*;

class PrototypeRuleTest {
  private final ObjectMapper mapper = new ObjectMapper();

  @Test
  void largeTradeTriggerDoesNotNeedAnInventoryScan() throws Exception {
    var cases = mapper.readTree(getClass().getResourceAsStream("/prototype-rule-cases.json"));
    var input = cases.valueStream().filter(row -> row.path("type").asInt() == 1)
        .findFirst().orElseThrow();
    var window = new RuleWindow(input.get("rule"), events(input.get("history")),
        () -> fail("A lot threshold should not load inventory"),
        MarketEvent.from((ObjectNode) input.get("event")));
    assertFalse(TradeRules.evaluate(1, window, SymbolCategories.Rules.EMPTY).isEmpty());
  }

  @TestFactory
  Stream<DynamicTest> matchesPrototypeTriggers() throws Exception {
    JsonNode cases = mapper.readTree(getClass().getResourceAsStream("/prototype-rule-cases.json"));
    assertEquals(34, cases.size());
    // The capture has symbol names only. Supply the same EURUSD group as the Demo directory.
    var catalog = new SymbolCategories.Rules(List.of(), Map.of("EURUSD", "Forex"));
    List<DynamicTest> tests = new ArrayList<>();
    for (var input : cases)
      tests.add(
          DynamicTest.dynamicTest(
              input.path("rule").path("name").asText(),
              () -> {
                int type = input.get("type").asInt();
                var w =
                    new RuleWindow(
                        input.get("rule"),
                        events(input.get("history")),
                        events(input.get("inventory")),
                        MarketEvent.from((ObjectNode) input.get("event")));
                var hits =
                    switch (type) {
                      case 1, 2, 3, 4, 8, 9, 10, 11, 19 -> TradeRules.evaluate(type, w, catalog);
                      case 5, 6, 7, 12, 13, 20, 21, 23 -> PortfolioRules.evaluate(type, w);
                      case 22, 66, 69, 77, 79 -> CrossAccountRules.evaluate(type, w);
                      default -> PerformanceRules.evaluate(type, w);
                    };
                assertFalse(hits.isEmpty(), "Expected trigger");
                double expected = Double.parseDouble(input.path("expected").asText());
                assertTrue(
                    hits.stream()
                        .anyMatch(
                            hit ->
                                Double.compare(expected, hit.value()) == 0
                                    || Math.abs(hit.value() - expected) < 1e-7),
                    "Metric differs from prototype");
              }));
    return tests.stream();
  }

  private List<MarketEvent> events(JsonNode rows) {
    var events = new ArrayList<MarketEvent>();
    rows.forEach(r -> events.add(MarketEvent.from((ObjectNode) r)));
    return events;
  }
}
