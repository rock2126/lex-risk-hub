package com.mt5.lex.risk.source;

import java.math.BigDecimal;
import java.sql.Connection;
import java.sql.SQLException;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

/** Position marks and deposit currency from the same broker daily report. */
@Component
public class Mt5DailyPositions {
  public record Mark(String symbol, BigDecimal signedLots, double profitUsd) {}

  private final Mt5SnapshotDatabase db;

  public Mt5DailyPositions(Mt5SnapshotDatabase db) {
    this.db = db;
  }

  public Map<String, Mark> preceding(Instant dayStart) {
    if (!db.configured()) return Map.of();
    var day = dayStart.atZone(db.zone()).toLocalDate().minusDays(1);
    return db.read(conn -> read(conn, day));
  }

  private Map<String, Mark> read(Connection conn, LocalDate day) throws SQLException {
    var columnTypes = new HashMap<String, String>();
    for (var r :
        TradingDatabase.rows(
            conn,
            """
            SELECT table_name tbl,data_type dtype FROM information_schema.columns
            WHERE table_schema=DATABASE() AND column_name='Datetime' AND table_name IN (?,?,?,?)
            """,
            "mt5_daily_positions",
            "mt5_daily_positions_" + day.getYear(),
            "mt5_daily",
            "mt5_daily_" + day.getYear())) {
      columnTypes.put(r.get("tbl").toString(), r.get("dtype").toString());
    }
    String positions = table(columnTypes, "mt5_daily_positions", day);
    String accounts = table(columnTypes, "mt5_daily", day);
    if (positions == null
        || accounts == null
        || !columnTypes.get(positions).equals(columnTypes.get(accounts))) return Map.of();
    boolean epoch = Set.of("bigint", "int").contains(columnTypes.get(positions));
    // Numeric MT5 report dates use broker calendar time. DATETIME exports store that time directly.
    var start = day.atStartOfDay();
    var end = start.plusDays(1);
    String query =
        """
        SELECT CAST(p.Login AS CHAR) login, CAST(p.Position AS CHAR) ticket,p.Symbol symbol,
               IF(p.Action=0,1,-1)*CAST(p.VolumeExt AS DECIMAL(30,0))/100000000 lots,
               CASE d.Currency WHEN 'USD' THEN p.Profit WHEN 'USC' THEN p.Profit/100 END pnl
        FROM %s p JOIN %s d ON d.Login=p.Login AND d.Datetime=p.Datetime
        WHERE p.Datetime>=? AND p.Datetime<? AND p.Action IN (0,1) AND p.VolumeExt>0
        """
            .formatted(positions, accounts);
    var result = new HashMap<String, Mark>();
    var seen = new HashSet<String>();
    for (var r :
        TradingDatabase.rows(
            conn,
            query,
            epoch ? start.toEpochSecond(ZoneOffset.UTC) : start,
            epoch ? end.toEpochSecond(ZoneOffset.UTC) : end)) {
      String key = r.get("login") + "|" + r.get("ticket");
      if (!seen.add(key)) result.remove(key);
      else if (r.get("pnl") instanceof Number pnl && Double.isFinite(pnl.doubleValue())) {
        result.put(
            key,
            new Mark(
                r.get("symbol").toString(),
                new BigDecimal(r.get("lots").toString()),
                pnl.doubleValue()));
      }
    }
    return result;
  }

  private static String table(Map<String, String> types, String name, LocalDate day) {
    String annual = name + "_" + day.getYear();
    return types.containsKey(annual) ? annual : types.containsKey(name) ? name : null;
  }
}
