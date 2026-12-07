package com.mt5.lex.risk.source;

import static com.mt5.lex.risk.source.Mt5Tables.*;

import com.mt5.lex.risk.DataMode;
import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/mt5")
public class Mt5SnapshotReports extends TradingLedgerReports {
  public Mt5SnapshotReports(Mt5SnapshotDatabase db, DataMode mode) {
    super(db, mode, "mt5");
  }

  @Override
  protected Report report(Connection conn, String kind, ReportDates dates, List<Object> params)
      throws SQLException {
    if (kind.equals("eod")) return EndOfDayPositions.mt5(conn, dates, db.zone(), params);
    if (dates.specified()
        && !Set.of("deals", "closed", "cash", "daily", "pnl", "company-pnl", "clients", "country")
            .contains(kind)) throw badFilter();
    return switch (kind) {
      case "accounts" -> new Report(ACCOUNT, "CAST(login AS UNSIGNED)", true, false);
      case "positions" ->
          new Report(POSITION, "updatedAt DESC,CAST(positionId AS UNSIGNED) DESC", true, true);
      case "orders" ->
          new Report(ORDER, "setupTime DESC,CAST(ticket AS UNSIGNED) DESC", true, true);
      case "symbols" ->
          new Report(
              "SELECT Symbol symbol,Description description,CurrencyBase"
                  + " baseCurrency,CurrencyProfit quoteCurrency,Digits digits,Point"
                  + " point,ContractSize unitsPerLot FROM mt5_symbols",
              "symbol",
              false,
              true);
      case "groups" ->
          new Report(
              "SELECT g.Currency currency,u.`Group` groupName,COUNT(*) accounts,SUM(t.Balance)"
                  + " balance,SUM(t.Equity) equity,SUM(t.Margin) margin,SUM(t.Profit) profit FROM"
                  + " mt5_accounts t"
                  + GROUPS
                  + " GROUP BY g.Currency,u.`Group`",
              "currency,groupName",
              false,
              false);
      case "currencies" ->
          new Report(
              """
WITH positions AS (
    SELECT s.CurrencyBase base,s.CurrencyProfit quote,
           IF(t.Action=0,1,-1)*CAST(t.VolumeExt AS DECIMAL(24))/100000000*t.ContractSize AS units,
           t.PriceCurrent price FROM mt5_positions t JOIN mt5_symbols s ON s.Symbol=t.Symbol
), legs AS (
    SELECT base asset,units exposure FROM positions WHERE base<>''
    UNION ALL SELECT quote,-units*price FROM positions WHERE quote<>''
) SELECT asset,SUM(exposure) netUnits FROM legs GROUP BY asset
""",
              "asset",
              false,
              false);
      case "exposure" ->
          new Report(
              "SELECT t.Symbol symbol,g.Currency currency,COUNT(*)"
                  + " positions,SUM(IF(t.Action=0,t.VolumeExt,0))/100000000"
                  + " buyLots,SUM(IF(t.Action=1,t.VolumeExt,0))/100000000"
                  + " sellLots,SUM(IF(t.Action=0,CAST(t.VolumeExt AS DECIMAL(24)),"
                  + " -CAST(t.VolumeExt AS DECIMAL(24))))/100000000 netLots,SUM(t.Profit) profit"
                  + " FROM mt5_positions t"
                  + GROUPS
                  + " GROUP BY t.Symbol,g.Currency",
              "symbol,currency",
              false,
              true);
      case "deals", "closed", "cash", "daily", "pnl", "company-pnl", "clients", "country" ->
          history(conn, kind, dates, params);
      default -> throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    };
  }

  private Report history(Connection conn, String kind, ReportDates dates, List<Object> params)
      throws SQLException {
    var tables = Mt5SnapshotDatabase.partitions(conn, "deals");
    if (tables.isEmpty())
      throw new ResponseStatusException(
          HttpStatus.SERVICE_UNAVAILABLE, "Missing MT5 deal partitions");
    String predicate =
        switch (kind) {
          case "deals" -> " WHERE 1=1";
          case "cash" -> " WHERE t.Action>1";
          default -> " WHERE t.Action IN (0,1) AND t.Entry IN (1,2,3)";
        };
    String closedFields = kind.equals("closed")
        ? ",u.Name name,u.`Group` groupName,t.PricePosition priceOpen,t.PriceSL priceSL,t.PriceTP priceTP,t.Comment comment"
        : "";
    String all =
        String.join(
            " UNION ALL ",
            tables.stream()
                .map(
                    t ->
                        "SELECT "
                            + DEAL_FIELDS
                            + closedFields
                            + ",g.Currency currency,u.Country country FROM "
                            + t
                            + " t"
                            + GROUPS
                            + predicate
                            + dates.mt5(params))
                .toList());
    String dimension =
        switch (kind) {
          case "daily" -> "DATE(dealTime)";
          case "pnl", "company-pnl" -> "symbol";
          case "clients" -> "login";
          case "country" -> "country";
          default -> null;
        };
    if (dimension == null)
      return new Report(all, "dealTime DESC,CAST(ticket AS UNSIGNED) DESC", true, true);
    String alias = kind.equals("daily") ? "day" : dimension;
    boolean company = kind.equals("company-pnl");
    String net =
        company
            ? "-SUM(profit+commission+swap+fee) companyClosedPnl"
            : "SUM(profit+commission+swap+fee) netProfit";
    String sql =
        "SELECT "
            + dimension
            + " AS "
            + alias
            + ",currency,COUNT(*) deals,SUM(IF(entryType=2,closedLots,lots)) lots,SUM(profit)"
            + " profit,SUM(commission) commission,SUM(swap) swap,SUM(fee)"
            + " fee,"
            + net
            + " FROM ("
            + all
            + ") d GROUP BY "
            + dimension
            + ",currency";
    return new Report(
        sql,
        kind.equals("daily")
            ? "day DESC,currency"
            : "currency," + (company ? "companyClosedPnl" : "netProfit") + " DESC," + alias,
        kind.equals("clients"),
        kind.equals("pnl") || company);
  }
}
