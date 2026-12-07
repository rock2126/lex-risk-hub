package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

/** Dealer-facing position export. Both layouts use the same first thirteen columns. */
enum TradeCsv {
  OPEN(
      "Current Price,Commission,Fee,Swap,Floating P&L,Currency,Comment",
      "priceCurrent,commission,fee,swap,profit,currency,comment"),
  CLOSED(
      "Close Time,Holding (s),Close Price,Reason,Commission,Fee,Swap,P&L,Currency,Comment",
      "closeTimeUtc,holdingSeconds,priceClose,reason,commission,fee,swap,profit,currency,comment");

  private final String header;
  private final List<String> keys;

  TradeCsv(String detailHeaders, String detailKeys) {
    header =
        "Server,Account,Name,Group,Country,Ticket,Type,Lots,Symbol,Open Time,Open Price,S/L,T/P,"
            + detailHeaders;
    keys =
        List.of(
            ("server,login,name,group,country,ticket,direction,volume,symbol,openTimeUtc,priceOpen,priceSL,priceTP,"
                    + detailKeys)
                .split(","));
  }

  static TradeCsv forSection(String dataset, String section) {
    if (!section.equals("positions")) return null;
    return switch (dataset) {
      case "hub-open" -> OPEN;
      case "hub-report" -> CLOSED;
      default -> null;
    };
  }

  String header() {
    return header;
  }

  String row(JsonNode row) {
    var cells = new ArrayList<String>(keys.size());
    for (String key : keys) {
      var value = row.path(key);
      String cell =
          switch (key) {
            case "holdingSeconds" -> {
              var start = row.path("openTimeUtc");
              var end = row.path("closeTimeUtc");
              yield start.isTextual() && end.isTextual()
                  ? Long.toString(
                      Duration.between(
                              Instant.parse(start.textValue()), Instant.parse(end.textValue()))
                          .getSeconds())
                  : "";
            }
            case "openTimeUtc", "closeTimeUtc" -> {
              String time = value.asText("");
              yield time.length() >= 19 ? time.substring(0, 19).replace('T', ' ') : time;
            }
            default ->
                value.isNumber()
                    ? value.decimalValue().stripTrailingZeros().toPlainString()
                    : value.asText("");
          };
      cells.add(value.isNumber() ? "\"" + cell + "\"" : ReportController.quote(cell));
    }
    return String.join(",", cells);
  }
}
