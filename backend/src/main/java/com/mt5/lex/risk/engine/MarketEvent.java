package com.mt5.lex.risk.engine;

import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.source.ProductCatalog;
import java.time.*;
import java.util.*;

record MarketEvent(
    String id, String kind, Instant time, String login, String symbol, ObjectNode data) {
  private static final Set<String> TRADES =
      Set.of("open", "trigger", "pending", "position", "close");
  private static final Set<String> OTHER = Set.of("account", "balance", "tick", "clock");
  private static final Instant EARLIEST = Instant.parse("1000-01-01T00:00:00Z");
  private static final Instant LATEST = Instant.parse("9999-12-31T23:59:59.999999Z");
  private static final Set<String> NUMERIC = Set.of(
      "lots", "volume", "bid", "ask", "profit", "balance", "equity", "margin", "credit",
      "commission", "swap", "fee", "amount", "marginLevel", "fxRate", "standardLotDivisor",
      "priceOpen", "priceClose", "priceCurrent", "priceOrder", "priceSL", "priceTP",
      "requestedPrice", "point", "unitsPerLot", "holdingSec", "notionalUsd", "netProfitUsd",
      "profitUsd", "balanceUsd", "equityUsd", "marginUsd", "creditUsd", "commissionUsd",
      "swapUsd", "feeUsd", "amountUsd", "dayStartProfitUsd");

  /** Validate an external batch before sorting, advancing the watermark or evaluating rules. */
  static void validateExternal(ObjectNode data, Instant latest) {
    if (data == null) throw new IllegalArgumentException("Missing event");
    if (!data.path("timeUtc").isString())
      throw new IllegalArgumentException("Missing or invalid event timestamp");
    Instant time = Instant.parse(data.path("timeUtc").asString());
    if (time.isBefore(EARLIEST) || time.isAfter(LATEST) || time.isAfter(latest))
      throw new IllegalArgumentException("Timestamp outside the source window");
    if (data.hasNonNull("openTimeUtc")) {
      if (!data.path("openTimeUtc").isString())
        throw new IllegalArgumentException("Invalid opening timestamp");
      Instant open = Instant.parse(data.path("openTimeUtc").asString());
      if (open.isBefore(EARLIEST) || open.isAfter(time))
        throw new IllegalArgumentException("Invalid opening time");
    }
    if (data.path("symbol").asText("").length() > 128
        || data.path("login").asText("").length() > 20)
      throw new IllegalArgumentException("Invalid source identity");
    for (var field : List.of("eventId", "kind", "login", "symbol", "positionId", "ticket",
        "side", "direction", "currency", "group", "baseCurrency", "quoteCurrency")) {
      if (data.path(field).isContainer())
        throw new IllegalArgumentException("Invalid event field");
    }
    if (data.hasNonNull("assetLegs")) {
      var legs = data.path("assetLegs");
      if (!legs.isArray()) throw new IllegalArgumentException("Invalid exposure legs");
      for (var leg : legs) {
        if (!leg.path("asset").isString() || leg.path("asset").asString().isBlank()
            || !leg.path("usd").isNumber() || !Double.isFinite(leg.path("usd").asDouble()))
          throw new IllegalArgumentException("Invalid exposure leg");
      }
    }
    if (data.hasNonNull("exposureRates")) {
      var rates = data.path("exposureRates");
      if (!rates.isObject()) throw new IllegalArgumentException("Invalid exposure rates");
      for (var rate : rates) {
        if (!rate.isNumber() || !Double.isFinite(rate.asDouble()) || rate.asDouble() <= 0)
          throw new IllegalArgumentException("Invalid exposure rate");
      }
    }
    for (String field : NUMERIC) {
      if (!data.hasNonNull(field)) continue;
      var number = data.path(field);
      if (!number.isNumber() || !Double.isFinite(number.asDouble()))
        throw new IllegalArgumentException("Expected a finite number");
    }
    if (data.hasNonNull("standardLotDivisor") && data.path("standardLotDivisor").asDouble() <= 0
        || data.hasNonNull("fxRate") && data.path("fxRate").asDouble() <= 0)
      throw new IllegalArgumentException("Invalid conversion factor");
    checkInteger(data, "tzOffsetMin", -1080, 1080);
    checkInteger(data, "tradingDayStartHour", 0, 23);
  }

  private static void checkInteger(ObjectNode data, String key, int min, int max) {
    if (!data.hasNonNull(key)) return;
    var value = data.path(key);
    if (!value.isIntegralNumber() || !value.canConvertToInt()
        || value.intValue() < min || value.intValue() > max)
      throw new IllegalArgumentException("Invalid day boundary");
  }

  static MarketEvent from(ObjectNode input) {
    ObjectNode data = input.deepCopy();
    String id = data.path("eventId").asText("");
    String kind = data.path("kind").asText("");
    String login = data.path("login").asText("");
    String symbol = data.path("symbol").asText("");
    if (id.isBlank() || id.length() > 140 || !(TRADES.contains(kind) || OTHER.contains(kind)))
      throw new IllegalArgumentException("Invalid event identity or kind");
    Instant time = Instant.parse(data.required("timeUtc").asText());
    if (!Set.of("tick", "clock").contains(kind) && !login.matches("[0-9]{1,20}"))
      throw new IllegalArgumentException("Invalid event login");
    if ((TRADES.contains(kind) || kind.equals("tick"))
        && (symbol.isBlank() || symbol.length() > 128))
      throw new IllegalArgumentException("Invalid event symbol");
    if (TRADES.contains(kind)) {
      String side =
          data.path("side").asText(data.path("direction").asText()).toLowerCase(Locale.ROOT);
      if (!Set.of("buy", "sell").contains(side))
        throw new IllegalArgumentException("Invalid trade direction");
      data.put("side", side);
      if (!data.hasNonNull("lots") && data.hasNonNull("volume"))
        data.set("lots", data.get("volume"));
      if (!data.path("lots").isNumber()
          || data.get("lots").asDouble() < 0
          || data.get("lots").asDouble() == 0 && !kind.equals("position"))
        throw new IllegalArgumentException("Invalid lots");
      if (!data.hasNonNull("positionId")) data.put("positionId", data.path("ticket").asText(id));
      if (data.hasNonNull("openTimeUtc")) {
        long millis =
            Duration.between(Instant.parse(data.get("openTimeUtc").asText()), time).toMillis();
        if (millis < 0) throw new IllegalArgumentException("Opening time is after event time");
        data.put("holdingSec", millis / 1000d);
      } else if (kind.equals("open") || kind.equals("trigger"))
        data.put("openTimeUtc", time.toString());
    }
    if (kind.equals("balance") && !data.path("amount").isNumber())
      throw new IllegalArgumentException("Balance amount required");
    if (kind.equals("tick")
        && (!(data.path("bid").asDouble() > 0)
            || !(data.path("ask").asDouble() >= data.path("bid").asDouble())
            || !Double.isFinite(data.path("ask").asDouble())))
      throw new IllegalArgumentException("Invalid bid/ask");
    double rate =
        data.path("fxRate")
            .asDouble(
                switch (data.path("currency").asText()) {
                  case "USD" -> 1d;
                  case "USC" -> .01d;
                  default -> Double.NaN;
                });
    if (rate > 0 && Double.isFinite(rate)) {
      for (String field :
          List.of(
              "profit",
              "balance",
              "equity",
              "margin",
              "credit",
              "commission",
              "swap",
              "fee",
              "amount")) {
        if (data.path(field).isNumber() && !data.hasNonNull(field + "Usd"))
          data.put(field + "Usd", data.get(field).asDouble() * rate);
      }
    }
    if (!data.hasNonNull("netProfitUsd")
        && List.of("profitUsd", "commissionUsd", "swapUsd", "feeUsd").stream()
            .allMatch(k -> data.path(k).isNumber())) {
      data.put(
          "netProfitUsd",
          data.get("profitUsd").asDouble()
              + data.get("commissionUsd").asDouble()
              + data.get("swapUsd").asDouble()
              + data.get("feeUsd").asDouble());
    }
    return new MarketEvent(id, kind, time, login, symbol, data);
  }

  String text(String field) {
    return data.path(field).asText("");
  }

  double number(String field) {
    return data.path(field).asDouble(Double.NaN);
  }

  boolean open() {
    return kind.equals("open") || kind.equals("trigger");
  }

  double lots() {
    return number("lots");
  }

  double standardLots() {
    return lots()
        / data.path("standardLotDivisor").asDouble(text("currency").equals("USC") ? 100 : 1);
  }

  String category() {
    return ProductCatalog.parentPath(text("symbolPath"));
  }

  int sign() {
    return text("side").equals("buy") ? 1 : -1;
  }

  LocalDate businessDay() {
    long offset =
        data.path("tzOffsetMin").asLong() * 60 - data.path("tradingDayStartHour").asLong() * 3600;
    return time.plusSeconds(offset).atZone(ZoneOffset.UTC).toLocalDate();
  }
}
