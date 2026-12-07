package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class Mt5Adapter implements SourceAdapter {
  private final SourceHttp http;
  private final Environment env;
  private final ObjectMapper mapper;
  private final List<String> logins;

  public Mt5Adapter(SourceHttp http, Environment env, ObjectMapper mapper) {
    this.http = http;
    this.env = env;
    this.mapper = mapper;
    logins =
        Arrays.stream(env.getProperty("risk.runtime.mt5-logins", "").split(","))
            .map(String::strip)
            .filter(s -> !s.isEmpty())
            .distinct()
            .toList();
    if (logins.stream().anyMatch(s -> !s.matches("[1-9][0-9]{0,19}")))
      throw new IllegalArgumentException("Invalid MT5 login list");
  }

  public long sourceId() {
    return 101;
  }

  public boolean configured() {
    return !logins.isEmpty() && !env.getProperty("risk.runtime.mt5-url", "").isBlank();
  }

  public Snapshot read(Instant through, Instant previous) {
    var items = new ArrayList<Item>();
    var events = new ArrayList<ObjectNode>();
    int historyDays = env.getProperty("risk.runtime.mt5-history-days", Integer.class, 31);
    if (historyDays < 1 || historyDays > 365)
      throw new IllegalArgumentException("Invalid history span");
    Instant from =
        previous == null ? through.minus(Duration.ofDays(historyDays)) : previous.minusSeconds(60);
    for (String login : logins) new AccountRead(login, through, items, events).read(from);
    return new Snapshot(items, events);
  }

  private final class AccountRead {
    final String login;
    final Instant through;
    final List<Item> items;
    final List<ObjectNode> events;
    final Map<String, BigDecimal> rates =
        new HashMap<>(Map.of("USD", BigDecimal.ONE, "USC", new BigDecimal("0.01")));
    final Map<String, ObjectNode> symbols = new HashMap<>();
    String group, currency;

    AccountRead(String login, Instant through, List<Item> items, List<ObjectNode> events) {
      this.login = login;
      this.through = through;
      this.items = items;
      this.events = events;
    }

    JsonNode query(String operation, ObjectNode args) {
      args.put("operation", operation).put("login", login);
      return http.read(
              env.getRequiredProperty("risk.runtime.mt5-url"),
              "/api/v1/manager/queries",
              env.getProperty("risk.runtime.mt5-token", ""),
              args)
          .required("data");
    }

    JsonNode query(String operation) {
      return query(operation, mapper.createObjectNode());
    }

    void read(Instant from) {
      var user = query("USER");
      verify(user);
      group = requiredText(user, "Group");
      var groupData = query("GROUP", mapper.createObjectNode().put("group", group));
      if (!requiredText(groupData, "Group").equals(group)) throw invalid("group identity");
      currency = requiredText(groupData, "Currency").toUpperCase(Locale.ROOT);
      var account = query("ACCOUNT");
      verify(account);
      var row = base("account", "account:" + login + ":" + through, through);
      for (String field : List.of("Balance", "Equity", "Margin", "MarginFree", "Credit")) {
        row.put(
            Character.toLowerCase(field.charAt(0)) + field.substring(1), decimal(account, field));
      }
      if (account.hasNonNull("MarginLevel"))
        row.put("marginLevel", decimal(account, "MarginLevel"));
      state("account", login, null, row);
      for (var raw : list(query("POSITIONS"))) {
        verify(raw);
        position(raw);
      }
      for (var raw : list(query("ORDERS"))) {
        verify(raw);
        order(raw);
      }
      for (long start = from.getEpochSecond(); start <= through.getEpochSecond(); ) {
        long end = Math.min(start + 31 * 86400, through.getEpochSecond() + 1);
        for (int offset = 0; ; offset += 1000) {
          if (offset > 1_000_000) throw invalid("history page limit");
          var deals =
              list(
                  query(
                      "DEALS",
                      mapper
                          .createObjectNode()
                          .put("fromSeconds", start)
                          .put("toSeconds", end)
                          .put("offset", offset)
                          .put("total", 1000)));
          if (deals.size() > 1000) throw invalid("history page");
          for (var raw : deals) {
            verify(raw);
            deal(raw);
          }
          if (deals.size() < 1000) break;
        }
        start = end;
      }
    }

    void state(String kind, String key, String symbol, ObjectNode row) {
      items.add(new Item(kind, key, login, symbol, row));
      events.add(row);
    }

    ObjectNode base(String kind, String id, Instant time) {
      return mapper
          .createObjectNode()
          .put("kind", kind)
          .put("eventId", id)
          .put("timeUtc", time.toString())
          .put("login", login)
          .put("group", group)
          .put("currency", currency)
          .put("fxRate", rate(currency))
          .put("tzOffsetMin", env.getProperty("risk.runtime.mt5-offset-minutes", Integer.class, 0));
    }

    BigDecimal rate(String code) {
      return rates.computeIfAbsent(
          code,
          key -> {
            var data =
                query(
                    "RATE_SELL",
                    mapper
                        .createObjectNode()
                        .put("base", key)
                        .put("currency", "USD")
                        .put("group", group)
                        .put("price", "0"));
            var value = decimal(data, "Rate");
            if (value.signum() <= 0) throw invalid("currency rate");
            return value;
          });
    }

    ObjectNode spec(String symbol) {
      return symbols.computeIfAbsent(
          symbol,
          key -> {
            var context = query("QUOTE_CONTEXT", mapper.createObjectNode().put("symbol", key));
            verify(context.required("User"));
            var info = context.required("Symbol");
            var tick = context.required("Tick");
            if (!group.equals(requiredText(context.get("User"), "Group"))
                || !key.equals(requiredText(info, "Symbol"))
                || !key.equals(requiredText(tick, "Symbol"))) throw invalid("quote identity");
            String quote = requiredText(info, "CurrencyProfit");
            String baseCurrency = info.path("CurrencyBase").asText("");
            var meta =
                mapper
                    .createObjectNode()
                    .put("unitsPerLot", decimal(info, "ContractSize"))
                    .put("point", decimal(info, "Point"))
                    .put("digits", info.required("Digits").asInt())
                    .put("baseCurrency", baseCurrency)
                    .put("quoteCurrency", quote)
                    .put("profitRate", rate(quote));
            if (meta.get("unitsPerLot").decimalValue().signum() <= 0
                || meta.get("point").decimalValue().signum() <= 0)
              throw invalid("contract specification");
            var exposure = meta.putObject("exposureRates");
            exposure.put(quote, rate(quote));
            if (baseCurrency.matches("[A-Z]{3}")
                && !Set.of("XAU", "XAG", "XPT", "BTC", "ETH", "SOL", "XRP").contains(baseCurrency))
              exposure.put(baseCurrency, rate(baseCurrency));
            Instant time = Instant.ofEpochMilli(decimal(tick, "SourceTimeMsc").longValueExact());
            if (!time.isAfter(Instant.EPOCH) || time.isAfter(through.plusSeconds(60)))
              throw invalid("quote timestamp");
            var observation =
                base("tick", "tick:" + login + ":" + key + ":" + time.toEpochMilli(), time)
                    .put("symbol", key)
                    .put("bid", decimal(tick, "Bid"))
                    .put("ask", decimal(tick, "Ask"));
            observation.setAll(meta);
            state("tick", login + ":" + key, key, observation);
            return meta;
          });
    }

    void position(JsonNode raw) {
      String id = numericId(raw, "Position"), symbol = requiredText(raw, "Symbol");
      var row = base("position", "position:" + login + ":" + id + ":" + through, through);
      trade(
          row,
          raw,
          symbol,
          volume(raw, "Volume"),
          side(raw.required("Action").asInt()),
          decimal(raw, "PriceOpen"));
      row.put("positionId", id)
          .put("priceCurrent", decimal(raw, "PriceCurrent"))
          .put("profit", decimal(raw, "Profit"))
          .put("openTimeUtc", time(raw, "TimeCreate").toString())
          .put("swap", decimal(raw, "Storage"));
      state("position", login + ":" + id, symbol, row);
    }

    void order(JsonNode raw) {
      int type = raw.required("Type").asInt();
      if (type < 2 || type > 7) throw invalid("pending order type");
      String id = numericId(raw, "Order"), symbol = requiredText(raw, "Symbol");
      var row =
          base("pending", "order:" + login + ":" + id, time(raw, "TimeSetup")).put("ticket", id);
      trade(
          row,
          raw,
          symbol,
          volume(raw, "VolumeCurrent"),
          type % 2 == 0 ? "buy" : "sell",
          decimal(raw, "PriceOrder"));
      state("pending", login + ":" + id, symbol, row);
    }

    void trade(
        ObjectNode row,
        JsonNode raw,
        String symbol,
        BigDecimal lots,
        String side,
        BigDecimal price) {
      if (lots.signum() <= 0) throw invalid("trade volume");
      var meta = spec(symbol);
      row.setAll(meta);
      row.put("lots", lots)
          .put("symbol", symbol)
          .put("side", side)
          .put("priceOpen", price)
          .put(
              "notionalUsd",
              lots.multiply(price)
                  .multiply(meta.get("unitsPerLot").decimalValue())
                  .multiply(meta.get("profitRate").decimalValue())
                  .abs());
      for (var key : List.of("SL", "TP"))
        if (raw.hasNonNull("Price" + key)) row.put("price" + key, decimal(raw, "Price" + key));
    }

    void deal(JsonNode raw) {
      String id = numericId(raw, "Deal");
      Instant at = time(raw, "Time");
      if (at.isAfter(through.plusSeconds(60))) throw invalid("deal timestamp");
      int action = raw.required("Action").asInt();
      String key = "deal:" + login + ":" + id;
      if (action != 0 && action != 1) {
        var amount = decimal(raw, "Profit");
        String kind =
            switch (action) {
              case 2 -> amount.signum() < 0 ? "withdraw" : "deposit";
              case 3 -> "credit";
              case 4 -> "charge";
              case 5 -> "correction";
              case 6 -> "bonus";
              case 7 -> "commission";
              case 15 -> "dividend";
              default -> throw invalid("deal action");
            };
        events.add(
            base("balance", key, at)
                .put("amount", amount)
                .put("balanceKind", kind)
                .put("comment", raw.path("Comment").asText("")));
        return;
      }
      String symbol = requiredText(raw, "Symbol"),
          position = numericId(raw, "PositionID"),
          execution = side(action);
      int entry = raw.required("Entry").asInt();
      if (entry < 0 || entry > 3) throw invalid("deal entry");
      BigDecimal total = volume(raw, "Volume"),
          closed = entry == 2 ? volume(raw, "VolumeClosed") : total;
      if (closed.signum() <= 0 || closed.compareTo(total) > 0) throw invalid("closed volume");
      var row =
          base(entry == 0 ? "open" : "close", key, at)
              .put("positionId", position)
              .put("ticket", id)
              .put("executionSide", execution);
      var price = decimal(raw, "Price");
      trade(row, raw, symbol, closed, entry == 0 ? execution : side(1 - action), price);
      if (entry != 0) {
        row.remove("priceOpen");
        row.put("priceClose", price);
      }
      row.put("profit", decimal(raw, "Profit"))
          .put("swap", decimal(raw, "Storage"))
          .put("fee", decimal(raw, "Fee"))
          .put("commission", decimal(raw, "Commission"))
          .put(
              "reason",
              switch (raw.path("Reason").asInt()) {
                case 4 -> "SL";
                case 5 -> "TP";
                case 6 -> "StopOut";
                default -> raw.path("Reason").asText();
              });
      events.add(row);
      if (entry == 2 && total.compareTo(closed) > 0) {
        var reversal = base("open", key + ":in", at).put("positionId", position).put("ticket", id);
        trade(reversal, raw, symbol, total.subtract(closed), execution, price);
        events.add(reversal);
      }
    }

    Instant time(JsonNode row, String prefix) {
      if (row.hasNonNull(prefix + "UtcMsc"))
        return Instant.ofEpochMilli(decimal(row, prefix + "UtcMsc").longValueExact());
      if (row.hasNonNull(prefix + "Utc"))
        return Instant.ofEpochSecond(decimal(row, prefix + "Utc").longValueExact());
      int offset = env.getRequiredProperty("risk.runtime.mt5-offset-minutes", Integer.class);
      long millis =
          row.hasNonNull(prefix + "Msc")
              ? decimal(row, prefix + "Msc").longValueExact()
              : decimal(row, prefix).movePointRight(3).longValueExact();
      return Instant.ofEpochMilli(millis).minusSeconds(offset * 60L);
    }

    void verify(JsonNode row) {
      if (!login.equals(row.path("Login").asText())) throw invalid("account identity");
    }
  }

  private static String side(int action) {
    return switch (action) {
      case 0 -> "buy";
      case 1 -> "sell";
      default -> throw invalid("trade direction");
    };
  }

  private static JsonNode list(JsonNode data) {
    if (!data.isArray()) throw invalid("collection");
    return data;
  }

  private static BigDecimal volume(JsonNode row, String k) {
    return row.hasNonNull(k + "Ext")
        ? decimal(row, k + "Ext").movePointLeft(8)
        : decimal(row, k).movePointLeft(4);
  }

  private static String numericId(JsonNode row, String k) {
    String id = requiredText(row, k);
    if (!id.matches("[1-9][0-9]{0,19}")) throw invalid(k);
    return id;
  }

  private static String requiredText(JsonNode row, String k) {
    String value = row.path(k).asText("");
    if (value.isBlank()) throw invalid(k);
    return value;
  }

  private static BigDecimal decimal(JsonNode row, String k) {
    return new BigDecimal(requiredText(row, k));
  }

  private static IllegalStateException invalid(String field) {
    return new IllegalStateException("Invalid MT5 " + field);
  }
}
