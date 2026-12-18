package com.mt5.lex.risk.source;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;

final class ManagerApiAdapter implements SourceAdapter {
  record Config(long id, String endpoint, String token, String server, ZoneId zone, long revision) {}

  private final Config config;
  private final ManagerApiClient client;
  private final ObjectMapper mapper;
  private final JdbcTemplate jdbc;

  ManagerApiAdapter(Config config, ManagerApiClient client, ObjectMapper mapper, JdbcTemplate jdbc) {
    this.config = config;
    this.client = client;
    this.mapper = mapper;
    this.jdbc = jdbc;
  }

  public long sourceId() { return config.id(); }

  public boolean configured() { return true; }

  public boolean readyFor(long revision) { return config.revision() == revision; }

  public Snapshot read(Instant through, Instant previous) {
    String path = "/api/v1/query/source-snapshot";
    Instant end = through;
    if (previous != null) {
      String stored = jdbc.queryForObject("SELECT deal_cursor FROM risk_source WHERE id=?", String.class, sourceId());
      try {
        var cursor = stored == null ? mapper.createObjectNode() : mapper.readTree(stored);
        Instant boundary = cursor.hasNonNull("managerDealThrough")
            ? Instant.parse(cursor.path("managerDealThrough").asText()) : previous;
        end = through.isBefore(boundary.plus(Duration.ofHours(12))) ? through : boundary.plus(Duration.ofHours(12));
        path += "?from_time=" + wallSeconds(boundary.minusSeconds(2)) + "&to_time=" + wallSeconds(end);
      } catch (tools.jackson.core.JacksonException invalid) {
        throw new IllegalStateException("Invalid Manager collection cursor", invalid);
      }
    }
    var result = client.get(config.endpoint(), config.token(), path).required("result");
    var snapshot = snapshot(result);
    // A stale cached baseline must not advance the deal window or overwrite newer holdings.
    if (snapshot.asOf().isBefore(through.minusSeconds(60))
        || snapshot.asOf().isAfter(Instant.now().plusSeconds(60)))
      throw new IllegalStateException("Manager snapshot clock out of range");
    snapshot.cursor().put("managerDealThrough", end.toString());
    return new Snapshot(snapshot.items(), snapshot.events(), snapshot.cursor(), snapshot.asOf(),
        end.isBefore(through), true);
  }

  Snapshot snapshot(JsonNode result) {
    if (!config.server().equals(result.path("server_name").asText()))
      throw new IllegalStateException("Manager server identity changed");
    for (String field : List.of("users", "accounts", "positions", "orders", "groups", "symbols", "deals"))
      if (!result.path(field).isArray()) throw new IllegalArgumentException("Incomplete Manager snapshot");
    long captured = result.path("captured_at").asLong(0);
    if (captured <= 0) throw new IllegalArgumentException("Missing Manager capture time");
    Instant at = Instant.ofEpochMilli(captured);
    var groups = index(result.path("groups"), "group");
    var users = index(result.path("users"), "login");
    var symbols = index(result.path("symbols"), "symbol");
    var accounts = index(result.path("accounts"), "login");
    index(result.path("positions"), "position");
    index(result.path("orders"), "order");
    index(result.path("deals"), "deal");
    if (!users.keySet().equals(accounts.keySet()))
      throw new IllegalArgumentException("Incomplete Manager account collection");
    var items = new ArrayList<Item>();
    var events = new ArrayList<ObjectNode>();
    for (var account : result.path("accounts")) {
      String login = id(account, "login");
      var e = base(users, groups, login, "account", "account:" + login, at);
      var user = users.get(login);
      if (user.path("country").isTextual()) e.put("country", user.path("country").asText());
      if (account.hasNonNull("floating")) e.put("floating", number(account, "floating"));
      for (var field : Map.of("balance", "balance", "equity", "equity", "credit", "credit",
          "profit", "profit", "margin", "margin", "margin_level", "marginLevel").entrySet())
        e.put(field.getValue(), number(account, field.getKey()));
      items.add(new Item("account", login, login, null, e));
    }
    for (var position : result.path("positions")) {
      String ticket = id(position, "position"), login = id(position, "login");
      var e = trade(position, users, groups, symbols, login, "position", ticket, at);
      e.put("positionId", ticket)
          .put("side", side(position.path("action").asText()))
          .put("lots", lots(position, "volume_ext", "volume"))
          .put("priceOpen", number(position, "price_open"))
          .put("priceCurrent", number(position, "price_current"))
          .put("profit", number(position, "profit"))
          .put("swap", number(position, "storage"))
          .put("priceSL", number(position, "price_sl")).put("priceTP", number(position, "price_tp"));
      long opened = position.path("time_create_msc").asLong(position.path("time_create").asLong() * 1000);
      if (opened > 0) e.put("openTimeUtc", utc(opened).toString());
      if (e.path("lots").decimalValue().signum() <= 0)
        throw new IllegalArgumentException("Invalid position volume");
      Mt5Amounts.position(e);
      items.add(new Item("position", login + ":" + ticket, login, e.path("symbol").asText(), e));
    }
    for (var order : result.path("orders")) {
      int type = Integer.parseInt(order.path("type").asText());
      if (type == 0 || type == 1) continue;
      if (type < 2 || type > 7) throw new IllegalArgumentException("Invalid pending order type");
      String ticket = id(order, "order"), login = id(order, "login");
      BigDecimal remaining = lots(order, "volume_current_ext", "volume_current");
      if (remaining.signum() == 0) continue;
      if (remaining.signum() < 0) throw new IllegalArgumentException("Invalid pending order volume");
      var e = trade(order, users, groups, symbols, login, "pending", ticket, at)
          .put("side", type % 2 == 0 ? "buy" : "sell")
          .put("lots", remaining)
          .put("priceOpen", number(order, "price_order")).put("priceOrder", number(order, "price_order"));
      items.add(new Item("pending", ticket, login, e.path("symbol").asText(), e));
    }
    for (var deal : result.path("deals")) {
      int action = Integer.parseInt(deal.path("action").asText());
      if (action < 0) throw new IllegalArgumentException("Invalid deal action");
      if (action > 2) continue;
      String login = id(deal, "login"), ticket = id(deal, "deal");
      long time = deal.path("time_msc").asLong(deal.path("time").asLong() * 1000);
      if (time <= 0) throw new IllegalArgumentException("Missing deal time");
      if (action == 2) {
        events.add(base(users, groups, login, "balance", "deal:" + ticket, utc(time))
            .put("amount", number(deal, "profit")));
        continue;
      }
      int entry = Integer.parseInt(deal.path("entry").asText());
      if (entry < 0 || entry > 3) throw new IllegalArgumentException("Invalid deal entry");
      BigDecimal volume = number(deal, "volume_lots");
      if (volume.signum() == 0) volume = number(deal, "volume_ext").movePointLeft(8);
      BigDecimal closed = number(deal, "volume_closed_lots");
      if (closed.signum() == 0) closed = number(deal, "volume_closed_ext").movePointLeft(8);
      if (volume.signum() <= 0 || entry == 2 && (closed.signum() <= 0 || closed.compareTo(volume) > 0))
        throw new IllegalArgumentException("Invalid deal volume");
      var e = trade(deal, users, groups, symbols, login, entry == 0 ? "open" : "close", ticket, utc(time))
          .put("eventId", "deal:" + ticket).put("positionId", id(deal, "position_id"))
          .put("side", (action == 0) == (entry == 0) ? "buy" : "sell")
          .put("executionSide", action == 0 ? "buy" : "sell")
          .put("priceSL", number(deal, "price_sl")).put("priceTP", number(deal, "price_tp"))
          .put("lots", entry == 2 ? closed : volume)
          .put("profit", number(deal, "profit")).put("commission", number(deal, "commission"))
          .put("swap", number(deal, "storage")).put("fee", number(deal, "fee"));
      e.put(entry == 0 ? "priceOpen" : "priceClose", number(deal, "price"));
      if (entry != 0 && number(deal, "price_position").signum() > 0)
        e.put("priceOpen", number(deal, "price_position"));
      e.put("reason", switch (deal.path("reason").asInt()) {
        case 4 -> "SL";
        case 5 -> "TP";
        case 6 -> "StopOut";
        default -> deal.path("reason").asText();
      });
      Mt5Amounts.notional(e, entry == 0 ? "priceOpen" : "priceClose");
      events.add(e);
      if (entry == 2 && volume.compareTo(closed) > 0) {
        var opening = e.deepCopy().put("eventId", "deal:" + ticket + ":in").put("kind", "open")
            .put("side", action == 0 ? "buy" : "sell")
            .put("lots", volume.subtract(closed))
            .put("priceOpen", number(deal, "price"));
        opening.remove(List.of("profit", "commission", "swap", "fee", "priceClose"));
        Mt5Amounts.notional(opening, "priceOpen");
        events.add(opening);
      }
    }
    for (var symbol : symbols.values()) {
      var row = mapper.createObjectNode().put("symbol", symbol.path("symbol").asText())
          .put("symbolPath", symbol.path("path").asText()).put("digits", symbol.path("digits").asInt())
          .put("unitsPerLot", number(symbol, "contract_size"))
          .put("profitCurrency", symbol.path("currency_profit").asText());
      items.add(new Item("symbol", row.path("symbol").asText(), null, row.path("symbol").asText(), row));
    }
    return new Snapshot(items, events, mapper.createObjectNode().put("managerCatalog", true), at, false, true);
  }

  private ObjectNode base(Map<String, JsonNode> users, Map<String, JsonNode> groups,
      String login, String kind, String id, Instant at) {
    var user = users.get(login);
    if (user == null) throw new IllegalArgumentException("Account identity missing from Manager snapshot");
    var group = groups.get(user.path("group").asText());
    if (group == null || group.path("currency").asText().isBlank())
      throw new IllegalArgumentException("Account currency unavailable");
    return mapper.createObjectNode().put("eventId", id).put("kind", kind).put("login", login)
        .put("name", user.path("name").asText()).put("group", user.path("group").asText())
        .put("currency", group.path("currency").asText()).put("timeUtc", at.toString())
        .put("tzOffsetMin", config.zone().getRules().getOffset(at).getTotalSeconds() / 60);
  }

  private ObjectNode trade(JsonNode row, Map<String, JsonNode> users, Map<String, JsonNode> groups,
      Map<String, JsonNode> symbols, String login, String kind, String ticket, Instant at) {
    String symbol = row.path("symbol").asText();
    var spec = symbols.get(symbol);
    if (spec == null) throw new IllegalArgumentException("Trading symbol unavailable");
    return base(users, groups, login, kind, kind + ":" + ticket, at).put("ticket", ticket)
        .put("symbol", symbol).put("symbolPath", spec.path("path").asText())
        .put("point", number(spec, "point")).put("unitsPerLot", number(spec, "contract_size"))
        .put("baseCurrency", spec.path("currency_base").asText())
        .put("quoteCurrency", spec.path("currency_profit").asText())
        .put("profitCurrency", spec.path("currency_profit").asText())
        .put("profitRate", number(row, "rate_profit"));
  }

  private long wallSeconds(Instant at) {
    return at.atZone(config.zone()).toLocalDateTime().toEpochSecond(ZoneOffset.UTC);
  }

  private Instant utc(long wallMillis) {
    var wall = LocalDateTime.ofInstant(Instant.ofEpochMilli(wallMillis), ZoneOffset.UTC);
    var offsets = config.zone().getRules().getValidOffsets(wall);
    if (offsets.size() != 1) throw new IllegalArgumentException("Ambiguous Manager timestamp");
    return wall.toInstant(offsets.get(0));
  }

  private static Map<String, JsonNode> index(JsonNode rows, String field) {
    var result = new LinkedHashMap<String, JsonNode>();
    for (var row : rows) {
      String key = row.path(field).asText("");
      if (key.isBlank() || result.put(key, row) != null)
        throw new IllegalArgumentException("Invalid or duplicate Manager identity");
    }
    return result;
  }

  private static String id(JsonNode row, String field) {
    String value = row.path(field).asText();
    if (!value.matches("[1-9][0-9]{0,19}")) throw new IllegalArgumentException("Invalid Manager ID");
    return value;
  }

  private static String side(String value) {
    return switch (value) {
      case "POSITION_BUY", "0" -> "buy";
      case "POSITION_SELL", "1" -> "sell";
      default -> throw new IllegalArgumentException("Invalid position direction");
    };
  }

  private static BigDecimal lots(JsonNode row, String extended, String standard) {
    var raw = number(row, extended);
    if (raw.signum() < 0) throw new IllegalArgumentException("Invalid extended volume");
    return raw.signum() > 0 ? raw.movePointLeft(8) : number(row, standard).movePointLeft(4);
  }

  private static BigDecimal number(JsonNode row, String field) {
    var value = row.path(field);
    return value.isMissingNode() ? BigDecimal.ZERO : new BigDecimal(value.asText());
  }
}
