package com.mt5.lex.risk.source;

import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Match closing executions to the start of the held side, in broker time. */
final class ClosedPositionHistory {
  private ClosedPositionHistory() {}

  static List<Map<String, Object>> rows(
      Connection conn, LocalDateTime from, LocalDateTime to, int lookbackDays) throws SQLException {
    if (from.isAfter(to) || lookbackDays < 0 || from.getYear() < 1000 || to.getYear() > 9998)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid closed report range");
    var tables = Mt5SnapshotDatabase.partitions(conn, "deals");
    if (tables.isEmpty()) throw new SQLException("Missing MT5 deal history");
    var closes = new ArrayList<String>();
    var history = new ArrayList<String>();
    var args = new ArrayList<Object>();
    // The report's end control specifies an inclusive broker minute.
    LocalDateTime end = to.withSecond(0).withNano(0).plusMinutes(1);
    LocalDateTime earliest = from.minusDays(lookbackDays);
    for (String table : tables) {
      int year = Integer.parseInt(table.substring("mt5_deals_".length()));
      if (year >= from.getYear() && year <= end.getYear()) {
        closes.add(
            """
SELECT Deal,Login,PositionID,Symbol,Action,Entry,VolumeClosedExt,VolumeExt,TimeMsc,PricePosition,
       PriceSL,PriceTP,Price,Reason,Commission,Fee,Storage,Profit,Comment
FROM %s WHERE Action IN (0,1) AND Entry IN (1,2,3) AND TimeMsc>=? AND TimeMsc<?
"""
                .formatted(table));
        args.add(from);
        args.add(end);
      }
      if (year >= earliest.getYear() && year <= end.getYear())
        history.add(
            """
SELECT t.Login,t.PositionID,t.Deal,t.TimeMsc,t.Entry,t.`Order`,t.VolumeExt,t.VolumeClosedExt
FROM %s t JOIN held h ON h.Login=t.Login AND h.PositionID=t.PositionID
WHERE t.Action IN (0,1) AND t.TimeMsc>=? AND t.TimeMsc<?
"""
                .formatted(table));
    }
    if (closes.isEmpty()) return List.of();
    for (int i = 0; i < history.size(); i++) {
      args.add(earliest);
      args.add(end);
    }
    args.add(lookbackDays);
    String sql =
        """
WITH closes AS (%s),
held AS (SELECT DISTINCT Login,PositionID FROM closes WHERE PositionID>0),
events AS (%s),
matched AS (
  SELECT Deal,COALESCE(
    MAX(CASE WHEN Entry=2 AND VolumeExt>VolumeClosedExt THEN TimeMsc END) OVER prior,
    MIN(CASE WHEN Entry=0 AND `Order`=PositionID THEN TimeMsc END) OVER prior
  ) AS opened FROM events
  WINDOW prior AS (PARTITION BY Login,PositionID ORDER BY TimeMsc,Deal ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
)
SELECT CAST(c.Deal AS CHAR) ticket,CAST(c.Login AS CHAR) login,u.Name name,u.`Group` groupName,u.Country country,
  c.Symbol symbol,IF(c.Action=1,'buy','sell') direction,
  IF(c.Entry=2,c.VolumeClosedExt,c.VolumeExt)/100000000 volume,
  m.opened openTimeUtc,c.TimeMsc closeTimeUtc,
  TIMESTAMPDIFF(MICROSECOND,m.opened,c.TimeMsc)/1000000 holdingSeconds,
  NULLIF(c.PricePosition,0) priceOpen,c.PriceSL priceSL,c.PriceTP priceTP,c.Price priceClose,c.Reason reason,
  c.Commission commission,c.Fee fee,c.Storage swap,c.Profit profit,g.Currency currency,c.Comment comment,
  (c.Profit+c.Commission+c.Storage+c.Fee)*CASE g.Currency WHEN 'USD' THEN 1 WHEN 'USC' THEN 0.01 END clientPnlUsd
FROM closes c LEFT JOIN matched m ON m.Deal=c.Deal AND m.opened>=DATE_SUB(c.TimeMsc, INTERVAL ? DAY)
LEFT JOIN mt5_users u ON u.Login=c.Login LEFT JOIN mt5_groups g ON g.`Group`=u.`Group`
ORDER BY c.TimeMsc DESC,c.Deal DESC
"""
            .formatted(String.join(" UNION ALL ", closes), String.join(" UNION ALL ", history));
    return TradingDatabase.rows(conn, sql, args.toArray());
  }
}
