package com.mt5.lex.risk.source;

import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/**
 * Reverse executions after the trading-day boundary from the current signed inventory. This
 * recovers lot balances, including partial closes and reversals, without inventing valuations.
 */
final class EndOfDayPositions {
  private EndOfDayPositions() {}

  static TradingLedgerReports.Report mt5(
      Connection connection, ReportDates dates, ZoneId zone, List<Object> parameters)
      throws SQLException {
    LocalDate day = completedDay(dates, zone);
    var tables = Mt5SnapshotDatabase.partitions(connection, "deals");
    if (tables.isEmpty()) throw unavailable();
    LocalDate today = LocalDate.now(zone);
    var movements = new ArrayList<String>();
    movements.add(
        """
        SELECT Login login,Position positionId,Symbol symbol,
               IF(Action=0,1,-1)*CAST(VolumeExt AS DECIMAL(30,0)) units
        FROM mt5_positions WHERE Action IN (0,1)
        """);
    for (int year = day.plusDays(1).getYear(); year <= today.getYear(); year++) {
      String table = "mt5_deals_" + year;
      if (!tables.contains(table)) throw unavailable();
      movements.add(
          """
SELECT Login,PositionID,Symbol,IF(Action=0,-1,1)*CAST(VolumeExt AS DECIMAL(30,0))
FROM %s WHERE Action IN (0,1) AND PositionID>0 AND TimeMsc>=?
"""
              .formatted(table));
    }
    for (int i = 1; i < movements.size(); i++) parameters.add(day.plusDays(1).atStartOfDay());
    // The earliest row in the first available partition is also the coverage boundary.
    String first = tables.get(0);
    var earliest =
        TradingDatabase.rows(connection, "SELECT MIN(TimeMsc) earliest FROM " + first)
            .get(0)
            .get("earliest");
    if (earliest == null || day.isBefore(LocalDate.parse(earliest.toString().substring(0, 10))))
      throw unavailable();
    var events = new ArrayList<String>();
    for (String table : tables) {
      if (table.compareTo("mt5_deals_" + day.getYear()) > 0) break;
      events.add(
          """
          SELECT d.Login,d.PositionID,d.Symbol,d.Deal,d.`Order`,d.Action,d.Entry,d.VolumeExt,
                 d.TimeMsc,d.Price,d.Digits,d.Commission,d.Comment
          FROM %s d JOIN held h USING (Login,PositionID,Symbol)
          WHERE d.Action IN (0,1) AND d.TimeMsc<?
          """
              .formatted(table));
      parameters.add(day.plusDays(1).atStartOfDay());
    }
    parameters.add(day);
    return report(String.join(" UNION ALL ", movements), String.join(" UNION ALL ", events));
  }

  private static TradingLedgerReports.Report report(String movements, String events) {
    // Reconcile both ledgers before exposing deal-derived fields. Partial exits preserve the
    // weighted opening basis when all additions precede them. More complex bases stay unknown.
    return new TradingLedgerReports.Report(
        """
WITH held AS (
  SELECT login,positionId,symbol,SUM(units) units
  FROM (%s) movements GROUP BY login,positionId,symbol HAVING SUM(units)<>0
), events AS (%s), ordered AS (
  SELECT e.*,ROW_NUMBER() OVER (PARTITION BY Login,PositionID,Symbol ORDER BY TimeMsc,Deal) seq
  FROM events e
), basis AS (
  SELECT Login,PositionID,Symbol,
         SUM(IF(Action=0,1,-1)*CAST(VolumeExt AS DECIMAL(30,0))) units,
         MIN(TimeMsc) openTime,
         CASE WHEN COUNT(CASE WHEN Entry<>0 THEN 1 END)=0
                   OR MAX(CASE WHEN Entry=0 THEN seq END)<MIN(CASE WHEN Entry<>0 THEN seq END)
              THEN ROUND(SUM(CASE WHEN Entry=0 THEN Price*VolumeExt END)
                        /NULLIF(SUM(CASE WHEN Entry=0 THEN VolumeExt END),0),MAX(Digits))
         END priceOpen,
         CASE WHEN COUNT(Commission)=COUNT(*) THEN SUM(CAST(Commission AS DECIMAL(30,8))) END commission,
         MAX(CASE WHEN seq=1 THEN NULLIF(TRIM(Comment),'') END) comment
  FROM ordered GROUP BY Login,PositionID,Symbol
  HAVING MAX(CASE WHEN seq=1 THEN Entry=0 AND `Order`=PositionID END)=1
     AND MIN(CASE WHEN Entry=0 THEN Action ELSE 1-Action END)
         =MAX(CASE WHEN Entry=0 THEN Action ELSE 1-Action END)
     AND COUNT(CASE WHEN Entry IN (0,1,3) AND VolumeExt>0
                     AND (Entry<>0 OR Price>0) THEN 1 END)=COUNT(*)
     AND IF(units>0,0,1)=MIN(CASE WHEN Entry=0 THEN Action ELSE 1-Action END)
)
SELECT CAST(? AS DATE) tradingDay,CAST(h.login AS CHAR) login,CAST(h.positionId AS CHAR) positionId,
       h.symbol,IF(h.units>0,'buy','sell') side,CAST(ABS(h.units) AS DECIMAL(38,8))/100000000 lots,
       b.openTime,b.priceOpen,b.commission,b.comment
FROM held h LEFT JOIN basis b USING (Login,PositionID,Symbol,units)
"""
            .formatted(movements, events),
        "login,symbol,positionId",
        true,
        true);
  }

  private static LocalDate completedDay(ReportDates dates, ZoneId zone) {
    LocalDate today = LocalDate.now(zone);
    LocalDate day =
        dates.to() != null ? dates.to() : dates.from() != null ? dates.from() : today.minusDays(1);
    if (!day.isBefore(today) || dates.from() != null && !dates.from().equals(day))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Choose one completed trading day");
    return day;
  }

  private static ResponseStatusException unavailable() {
    return new ResponseStatusException(
        HttpStatus.UNPROCESSABLE_ENTITY, "The execution ledger does not cover this date");
  }
}
