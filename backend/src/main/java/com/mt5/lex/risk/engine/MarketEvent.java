package com.mt5.lex.risk.engine;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.source.ProductCatalog;
import java.time.*;
import java.util.*;

record MarketEvent(
    String id, String kind, Instant time, String login, String symbol, ObjectNode data) {
  private static final Set<String> TRADES =
      Set.of("open", "trigger", "pending", "position", "close");
  private static final Set<String> OTHER = Set.of("account", "balance", "tick", "clock");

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
            || data.path("ask").asDouble() < data.path("bid").asDouble()))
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
