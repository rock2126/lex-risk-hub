package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;
import java.time.*;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

class ManagerApiAdapterTest {
  private final ObjectMapper mapper = new ObjectMapper();

  private ManagerApiAdapter adapter() {
    return new ManagerApiAdapter(new ManagerApiAdapter.Config(1001, "http://localhost", null,
        "Broker-Live", ZoneId.of("Europe/Helsinki"), 1), mock(ManagerApiClient.class), mapper,
        mock(JdbcTemplate.class));
  }

  private ObjectNode baseline() throws Exception {
    return (ObjectNode) mapper.readTree("""
        {"server_name":"Broker-Live","captured_at":1796724000000,
         "users":[{"login":"101","name":"A","group":"real"}],
         "accounts":[{"login":"101","balance":100,"equity":105}],
         "groups":[{"group":"real","currency":"USD"}],
         "symbols":[{"symbol":"EURUSD","path":"Forex\\\\EURUSD","point":0.00001,
           "digits":5,"contract_size":100000,"currency_base":"EUR","currency_profit":"USD"}],
         "positions":[{"position":"11","login":"101","symbol":"EURUSD","action":"POSITION_BUY",
           "volume_ext":"57000000","time_create":1796716800,"price_open":1.1}],
         "orders":[{"order":"12","login":"101","symbol":"EURUSD","type":"2",
           "volume_current_ext":1000000,"price_order":1.05}],"deals":[]}
        """);
  }

  @Test
  void projectsCompleteManagerBaselineWithoutMixingBrokerIdentities() throws Exception {
    var snapshot = adapter().snapshot(baseline());
    assertEquals(4, snapshot.items().size());
    var position = snapshot.items().stream().filter(i -> i.kind().equals("position")).findFirst().orElseThrow();
    assertEquals("0.57000000", position.data().path("lots").decimalValue().toPlainString());
    assertEquals("USD", position.data().path("currency").asText());
    assertEquals("buy", position.data().path("side").asText());
    assertEquals("2026-12-08T06:00:00Z", position.data().path("openTimeUtc").asText());
    assertTrue(snapshot.cursor().path("managerCatalog").asBoolean());
    assertThrows(IllegalStateException.class,
        () -> adapter().snapshot(baseline().put("server_name", "Other-Broker")));
  }

  @Test
  void rejectsPartialSnapshotsAndUnknownAccountOrSymbolRatherThanClearingInventory() throws Exception {
    var missing = baseline();
    missing.remove("positions");
    assertThrows(IllegalArgumentException.class, () -> adapter().snapshot(missing));
    var foreign = baseline();
    ((ObjectNode) foreign.path("positions").get(0)).put("login", "999");
    assertThrows(IllegalArgumentException.class, () -> adapter().snapshot(foreign));
  }

  @Test
  void splitsReversalsWithoutDuplicatingClosingProfit() throws Exception {
    var data = baseline();
    ((tools.jackson.databind.node.ArrayNode) data.path("deals")).addObject()
        .put("deal", "21").put("login", "101").put("position_id", "11")
        .put("symbol", "EURUSD").put("action", "1").put("entry", "2")
        .put("time", 1796716800).put("price", 1.2).put("volume_lots", 0.7)
        .put("volume_closed_lots", 0.5).put("profit", 10)
        .put("rate_profit", 1).put("price_sl", 1.2).put("reason", 4);
    var events = adapter().snapshot(data).events();
    assertEquals(2, events.size());
    assertEquals("close", events.get(0).path("kind").asText());
    assertEquals(0.5, events.get(0).path("lots").asDouble());
    assertEquals("open", events.get(1).path("kind").asText());
    assertEquals(0.2, events.get(1).path("lots").asDouble());
    assertEquals(60000, events.get(0).path("notionalUsd").asInt());
    assertEquals(24000, events.get(1).path("notionalUsd").asInt());
    assertEquals("SL", events.get(0).path("reason").asText());
    assertEquals(1.2, events.get(0).path("priceSL").asDouble());
    assertFalse(events.get(1).has("profit"));
  }

  @Test
  void rejectsDuplicateAndIncompleteCollectionsAndNonpositivePositions() throws Exception {
    for (String name : java.util.List.of("positions", "accounts", "orders", "users", "symbols", "groups")) {
      var duplicate = baseline();
      ((tools.jackson.databind.node.ArrayNode) duplicate.get(name)).add(duplicate.get(name).get(0));
      assertThrows(IllegalArgumentException.class, () -> adapter().snapshot(duplicate), name);
    }
    var incomplete = baseline();
    incomplete.putArray("accounts");
    assertThrows(IllegalArgumentException.class, () -> adapter().snapshot(incomplete));
    var invalid = baseline();
    ((ObjectNode) invalid.path("positions").get(0)).put("volume_ext", 0);
    assertThrows(IllegalArgumentException.class, () -> adapter().snapshot(invalid));
  }

  @Test
  void projectsCurrencyLegsAndNotionalOnlyWithKnownConversion() throws Exception {
    var root = baseline();
    ((ObjectNode) root.path("positions").get(0)).put("rate_profit", 1).put("price_current", 1.25);
    var group = (ObjectNode) root.path("groups").get(0);
    for (String currency : java.util.List.of("USD", "USC", "EUR")) {
      group.put("currency", currency);
      var item = adapter().snapshot(root).items().stream().filter(i -> i.kind().equals("position"))
          .findFirst().orElseThrow().data();
      if (currency.equals("EUR")) {
        assertFalse(item.has("notionalUsd"));
        assertFalse(item.has("exposureRates"));
      } else {
        double factor = currency.equals("USD") ? 1 : .01;
        assertEquals(62700 * factor, item.path("notionalUsd").doubleValue(), 1e-8);
        assertEquals(1.25 * factor, item.path("exposureRates").path("EUR").asDouble(), 1e-8);
      }
    }
  }

  @Test
  void currentOrdersDoNotTurnMarketExecutionsOrEmptyOrdersIntoPendingPositions() throws Exception {
    var data = baseline();
    var orders = (tools.jackson.databind.node.ArrayNode) data.path("orders");
    orders.addObject().put("order", "31").put("login", "101").put("type", "0");
    orders.addObject().put("order", "32").put("login", "101").put("type", "1");
    orders.addObject().put("order", "33").put("login", "101").put("type", "2")
        .put("symbol", "EURUSD").put("volume_current_ext", 0);
    assertEquals(1, adapter().snapshot(data).items().stream().filter(i -> i.kind().equals("pending")).count());
  }
}
