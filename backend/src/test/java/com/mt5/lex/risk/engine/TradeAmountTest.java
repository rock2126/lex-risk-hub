package com.mt5.lex.risk.engine;

import static org.junit.jupiter.api.Assertions.*;

import tools.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.SymbolCategories;
import java.util.List;
import org.junit.jupiter.api.Test;

class TradeAmountTest {
  @Test
  void centGroupDoesNotDivideAlreadyConvertedUscByOneHundredAgain() {
    var mapper = new ObjectMapper();
    var config = mapper.createObjectNode();
    config.putObject("params").put("usdThreshold", 1000).put("centGroupKeywords", "*cent*");
    var raw = mapper.createObjectNode().put("login", "7").put("timeUtc", "2026-01-01T00:00:00Z")
        .put("kind", "open").put("eventId", "trade-1").put("symbol", "EURUSD")
        .put("side", "buy").put("lots", 1).put("notionalUsd", 1000).put("group", "real-cent");
    for (String currency : List.of("USC", "USD")) {
      var event = MarketEvent.from(raw.put("currency", currency));
      var hits = TradeRules.evaluate(2, new RuleWindow(config, List.of(), List.of(), event),
          SymbolCategories.Rules.EMPTY);
      if (currency.equals("USC")) assertEquals(1000, hits.get(0).value());
      else assertTrue(hits.isEmpty());
    }
  }
}
