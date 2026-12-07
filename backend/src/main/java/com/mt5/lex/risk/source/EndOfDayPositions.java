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
    LocalDate today = LocalDate.now(zone);
    var movements = new ArrayList<String>();
    movements.add(
        """
        SELECT Login login,Position positionId,Symbol symbol,
               IF(Action=0,1,-1)*CAST(VolumeExt AS DECIMAL(38,8))/100000000 lots
        FROM mt5_positions WHERE Action IN (0,1)
        """);
    for (int year = day.plusDays(1).getYear(); year <= today.getYear(); year++) {
      String table = "mt5_deals_" + year;
      if (!tables.contains(table)) throw unavailable();
      movements.add(
          """
SELECT Login,PositionID,Symbol,IF(Action=0,-1,1)*CAST(VolumeExt AS DECIMAL(38,8))/100000000
FROM %s WHERE Action IN (0,1) AND PositionID>0 AND TimeMsc>=?
"""
              .formatted(table));
    }
    parameters.add(day);
    for (int i = 1; i < movements.size(); i++) parameters.add(day.plusDays(1).atStartOfDay());
    // The earliest row in the first available partition is also the coverage boundary.
    String first = tables.get(0);
    var earliest =
        TradingDatabase.rows(connection, "SELECT MIN(TimeMsc) earliest FROM " + first)
            .get(0)
            .get("earliest");
    if (earliest == null || day.isBefore(LocalDate.parse(earliest.toString().substring(0, 10))))
      throw unavailable();
    return balance(String.join(" UNION ALL ", movements));
  }

  private static TradingLedgerReports.Report balance(String movements) {
    return new TradingLedgerReports.Report(
        """
SELECT CAST(? AS DATE) tradingDay,CAST(login AS CHAR) login,CAST(positionId AS CHAR) positionId,
       symbol,IF(SUM(lots)>0,'buy','sell') side,ABS(SUM(lots)) lots
FROM (%s) movements GROUP BY login,positionId,symbol HAVING SUM(lots)<>0
"""
            .formatted(movements),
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
