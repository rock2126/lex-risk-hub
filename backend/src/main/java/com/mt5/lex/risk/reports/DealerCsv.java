package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

enum DealerCsv {
  CUSTOMER_ACCOUNTS(
      "Client|Server|Account|Name|Group|Country|Currency|Balance|Credit|Equity|Floating|Margin|Free"
          + " Margin|Margin Level|Equity (USD)|Floating (USD)|Closed P&L (range · USD)|Net P&L"
          + " (range · USD)|Deposits (USD)|Withdrawals (USD)|Net Deposit (range · USD)",
      "client server login name group country currency balance credit equity floating margin"
          + " marginFree marginLevel equityUsd floatingUsd closedPnlUsd netPnlUsd depositUsd"
          + " withdrawUsd netDepositUsd",
      true),
  CUSTOMER_POSITIONS(
      "Client|Server|Account|Type|Lots|Symbol|Open Time|Open Price|S/L|T/P|Current"
          + " Price|Swap|Floating P&L|Currency|Comment",
      "client server login direction volume symbol openTimeUtc priceOpen priceSL priceTP"
          + " priceCurrent swap profit currency comment",
      true),
  SYMBOL_RISK(
      "Symbol|Category|Long|Short|Net Lots|Position Count|Net Notional (USD)|Long Notional|Short"
          + " Notional|Day P&L|Realised|Floating Change|Unrealised (Floating)|Volume (USD)|Current"
          + " DPM|Server",
      "symbol category longLots shortLots netLots positionCount netNotionalUsd longVolumeUsd"
          + " shortVolumeUsd dayPnlUsd realisedUsd floatingChangeUsd unrealisedUsd tradeVolumeUsd"
          + " profitPerMm servers",
      true),
  CURRENCY(
      "Currency|Net Lots|Rate → USD|Net Exposure (USD)|Exposure (M)|Hedge Coverage",
      "currency netVolume rate netUsd exposureM coverage",
      true),
  CURRENCY_SYMBOLS("Symbol|Net Lots|Net Exposure (USD)", "symbol netLots netNotionalUsd", true),
  DAILY(
      "Trading Day|Volume (USD)|Trades|Deposit|Withdrawal|Net Deposit|Floating P&L"
          + " (company)|Realised (company)|Floating Change (company)|Interval P&L (company)|DPM",
      "date volumeUsd trades depositUsd withdrawalUsd netDepositUsd floatingUsd dayPnlUsd"
          + " floatingChangeUsd dayTotalUsd dpm",
      true),
  COUNTRY(
      "Country|Closed Lots|Volume (USD)|Closed P&L (company)|Interval P&L (company)|Net"
          + " Lots|Floating P&L (company)|Realised (company · today)|Day P&L"
          + " (company)|Deposit|Withdrawal|Net Deposit|DPM",
      "country lots tradeVolumeUsd pnlUsd intervalPnlUsd netLots floatingUsd realisedUsd dayPnlUsd"
          + " depositUsd withdrawUsd netDepositUsd dpm",
      true),
  SYMBOL_PNL(
      "Symbol|Closed Trades|Volume (USD)|Closed Lots|Closed P&L (company)|Interval P&L"
          + " (company)|DPM|Client Win Rate",
      "symbol positions tradeVolumeUsd lots pnlUsd intervalPnlUsd dpm clientWinRate",
      true),
  EOD(
      "Server|Position ID|Account|Name|Country|Symbol|Direction|Lots|Open Time|Open Price|Market"
          + " Price|Commission|Taxes|Agent Commission|Swap|P&L|Currency|Comment",
      "server positionId login name country symbol direction lots openTime openPrice marketPrice"
          + " commission taxes agentCommission swap profit currency comment",
      false),
  BALANCE(
      "Time|Server|Account|Name|Order #|Group|Type|CCY|Amount (orig)|Amount (USD)|Comment",
      "dealTimeUtc server login name dealId group kind ccy amount amountUsd comment",
      false),
  RECENT(
      "Server|Account|Name|Country|Range Realised P&L (client)",
      "server login name country pnlUsd",
      true),
  CLIENTS(
      "#|Server|Account|Name|Country|Group|Closed P&L (company)|Interval P&L (company)|A-Book P&L"
          + " (company)|B-Book P&L (company)|Trades|Closed Lots",
      "rank server login name country group pnlUsd todayPnlUsd pnlA pnlB trades closedLots",
      true);

  private static final Map<String, String> BALANCE_TYPES =
      Map.of(
          "deposit",
          "External deposit",
          "withdraw",
          "External withdrawal",
          "refund_wd",
          "Withdrawal refund",
          "transfer_in",
          "Transfer in",
          "transfer_out",
          "Transfer out",
          "refund_tf",
          "Transfer refund",
          "transfer",
          "Transfer (legacy)",
          "credit",
          "Credit",
          "other",
          "Other");
  private final String header;
  private final List<String> keys;

  DealerCsv(String titles, String keys, boolean quoted) {
    var columns = Arrays.stream(titles.split("\\|"));
    this.header =
        String.join(",", (quoted ? columns.map(ReportController::quote) : columns).toList());
    this.keys = List.of(keys.split(" "));
  }

  static DealerCsv forSection(String dataset, String section) {
    return switch (dataset + "/" + section) {
      case "hub-daily/rows", "hub-daily/daily-scoped" -> DAILY;
      case "hub-symrisk/rows" -> SYMBOL_RISK;
      case "hub-country/rows" -> COUNTRY;
      case "hub-sympnl/rows" -> SYMBOL_PNL;
      case "hub-eodpos/rows" -> EOD;
      case "hub-balance/rows" -> BALANCE;
      case "hub-clients/topProfit", "hub-clients/topLoss" -> CLIENTS;
      default -> null;
    };
  }

  String header() {
    return header;
  }

  String row(JsonNode row, int rank) {
    return String.join(
        ",",
        keys.stream()
            .map(
                key ->
                    key.equals("category")
                        ? ReportController.quote(ReportSymbol.category(row.path("symbol").asText()))
                        : cell(
                            key,
                            this == BALANCE
                                    && key.equals("dealTimeUtc")
                                    && row.hasNonNull("dealTimeServer")
                                ? row.get("dealTimeServer")
                                : row.path(key),
                            rank))
            .toList());
  }

  private String cell(String key, JsonNode value, int rank) {
    if (key.equals("rank")) return "\"" + rank + "\"";
    if (value.isNumber())
      return "\"" + value.decimalValue().stripTrailingZeros().toPlainString() + "\"";
    String text = value.asText("");
    if ((key.equals("openTime") || key.equals("dealTimeUtc")) && text.length() >= 19)
      text = text.substring(0, 19).replace('T', ' ');
    if (key.equals("kind")) text = BALANCE_TYPES.getOrDefault(text, text);
    return ReportController.quote(text);
  }
}
