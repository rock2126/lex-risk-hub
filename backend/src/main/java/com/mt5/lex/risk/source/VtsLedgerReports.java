package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import java.sql.*;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Read-only reports backed by the VTS trading ledger. */
@RestController
@RequestMapping("/api/vts/ledger")
public class VtsLedgerReports extends TradingLedgerReports {
  public VtsLedgerReports(VtsTradingDatabase database, DataMode mode) {
    super(database, mode, "vts-ledger");
  }

  @Override
  protected Report report(Connection conn, String kind, ReportDates dates, List<Object> parameters)
      throws SQLException {
    if (kind.equals("eod")) return EndOfDayPositions.vts(conn, dates, parameters);
    if (kind.equals("daily-balances")) {
      return Report.accountStatement(
          """
          SELECT d.day_str tradingDay, d.trade_account_id login, d.money recordedBalance
          FROM operation_user_daymoney d WHERE 1=1
          """
              + dates.archiveDays("d.day_str", parameters),
          "tradingDay DESC,login",
          false);
    }
    if (kind.equals("overnight-fees")) {
      return Report.accountStatement(
          """
          SELECT f.settlement_date tradingDay, f.bag_order_id positionId, p.trade_account_id login,
                 p.symbol, f.currency, f.native_fees nativeFees, f.usd_fees usdFees
          FROM trade_inventory_fee_settlement f LEFT JOIN trade_bag_order p ON p.id=f.bag_order_id
          WHERE 1=1
          """
              + dates.archiveDays("f.settlement_date", parameters),
          "tradingDay DESC,positionId",
          true);
    }
    if (dates.specified()) throw badFilter();
    return switch (kind) {
      case "allocation" ->
          new Report(
              """
SELECT lot.fill_id ticket, lot.position_id positionId, r.trade_account_id login,r.symbol,
       IF(lot.source_code IS NULL,'B','A') book, lot.source_code liquidityProvider,
       lot.open_side side,lot.lots openedLots,lot.closed_internal closedLots,
       lot.lots-lot.closed_internal remainingLots
FROM trade_hedge_lot lot JOIN trade_records r ON r.id=lot.fill_id
""",
              "ticket DESC",
              true,
              true);
      case "close-allocations" ->
          new Report(
              """
SELECT a.close_fill_id ticket,a.lot_id openingTicket,lot.position_id positionId,r.trade_account_id login,
       r.symbol,lot.source_code liquidityProvider,a.lots closedLots,a.price executionPrice
FROM trade_hedge_allocation a JOIN trade_hedge_lot lot ON lot.fill_id=a.lot_id
JOIN trade_records r ON r.id=a.close_fill_id
""",
              "ticket DESC,openingTicket",
              true,
              true);
      case "reconciliation" ->
          new Report(
              """
SELECT l.fill_id ticket,l.position_id positionId,r.trade_account_id login,r.symbol,l.open_side side,
       l.source_code liquidityProvider,l.lots-l.closed_internal internalLots,
       COALESCE(h.hedged,0) hedgedLots,l.lots-l.closed_internal-COALESCE(h.hedged,0) unhedgedLots
FROM trade_hedge_lot l JOIN trade_records r ON r.id=l.fill_id
LEFT JOIN (SELECT lot_id,SUM(IF(opening,filled,-filled)) hedged FROM trade_hedge_leg GROUP BY lot_id) h
  ON h.lot_id=l.fill_id WHERE l.source_code IS NOT NULL
""",
              "ticket DESC",
              true,
              true);
      case "hedges" ->
          new Report(
              """
SELECT leg.id legId,leg.fill_id ticket,r.trade_account_id login,leg.symbol,
       leg.source_code liquidityProvider,leg.side,IF(leg.opening,'open','close') entryType,
       leg.lots requestedLots,leg.filled filledLots,leg.exec_price executionPrice,
       leg.state executionState,leg.lp_order_id lpOrderId
FROM trade_hedge_leg leg JOIN trade_records r ON r.id=leg.fill_id
""",
              "legId DESC",
              true,
              true);
      default -> throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    };
  }
}
