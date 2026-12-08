package com.mt5.lex.risk.engine;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

class VolatilityRuleTest {
  private final ObjectMapper mapper = new ObjectMapper();

  @Test
  void pointsAreMinimumQuoteUnitsAndPercentIsPriceRelative() {
    var params = mapper.createObjectNode().put("mode", "points");
    assertEquals(3, TradeRules.quoteMove(params, 1.0, 1.00003, 0.00001), 1e-10);
    params.put("mode", "percent");
    assertEquals(0.003, TradeRules.quoteMove(params, 1.0, 1.00003, 0.00001), 1e-10);
  }

  @Test
  void alertTextIdentifiesSymbolWindowAndMetricUnit() {
    var event = mapper.createObjectNode().put("eventId", "q:1").put("kind", "tick")
        .put("symbol", "EURUSD").put("timeUtc", "2026-12-08T09:00:00Z").put("bid", 1.0).put("ask", 1.0001);
    var rule = mapper.createObjectNode();
    var params = rule.putObject("params").put("mode", "points").put("timeWindowSec", 60).put("maxFluctuation", 3);
    var hit = new RuleWindow.Hit("EURUSD", 3, MarketEvent.from(event), "报价波动");
    assertEquals("波动率 · EURUSD 60s 报价波动 3 点（阈值 3 点）", TradeRules.quoteSummary("波动率", rule, hit));
    params.put("mode", "percent");
    assertTrue(TradeRules.quoteSummary("Volatility", rule, hit).contains("3%"));
  }
}
