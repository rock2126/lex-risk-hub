package com.mt5.lex.risk.source;

import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public record SnapshotSlippage(Mt5SnapshotDatabase db) {
  public record Bin(
      LocalDate day,
      String login,
      String group,
      String currency,
      String symbol,
      Long points,
      long fills) {}

  public List<Bin> load(Instant clock, int days) {
    var end = LocalDateTime.ofInstant(clock, db.zone());
    var start = end.toLocalDate().minusDays(days).atStartOfDay();
    return db.read(
        conn -> {
          var orders = Mt5SnapshotDatabase.partitions(conn, "orders");
          var deals = Mt5SnapshotDatabase.partitions(conn, "deals");
          if (orders.isEmpty() || deals.isEmpty())
            throw new SQLException("Missing MT5 execution history");
          var result = new ArrayList<Bin>();
          for (String table : deals) {
            int year = Integer.parseInt(table.substring(10));
            if (year < start.getYear() || year > end.getYear()) continue;
            // A pending order can originate in an earlier partition. Prefer the fill's year.
            var joins = new StringBuilder();
            var prices = new StringJoiner(",", "COALESCE(", ",NULL)");
            var ordered = new ArrayList<>(orders);
            ordered.sort(Comparator.comparing(name -> !name.endsWith(Integer.toString(year))));
            for (int i = 0; i < ordered.size(); i++) {
              String o = "o" + i;
              joins
                  .append(" LEFT JOIN ")
                  .append(ordered.get(i))
                  .append(" ")
                  .append(o)
                  .append(
                      " ON "
                          + o
                          + ".`Order`=t.`Order` AND "
                          + o
                          + ".Login=t.Login AND "
                          + o
                          + ".Symbol=t.Symbol ");
              prices.add(o + ".PriceOrder");
            }
            String sql =
                """
                SELECT DATE(t.TimeMsc), t.Login, u.`Group`, g.Currency, t.Symbol,
                  CASE WHEN %1$s>0 AND t.Price>0 AND t.Digits BETWEEN 0 AND 12 THEN
                    CAST(ROUND((CAST(%1$s AS DECIMAL(32,12))-CAST(t.Price AS DECIMAL(32,12)))
                    *POWER(10,t.Digits))*IF(t.Action=0,1,-1) AS SIGNED) END AS points, COUNT(*)
                FROM %2$s t %3$s %4$s WHERE t.Action IN (0,1) AND t.TimeMsc BETWEEN ? AND ?
                GROUP BY 1,2,3,4,5,6
                """
                    .formatted(prices, table, Mt5Tables.GROUPS, joins);
            try (var stmt = conn.prepareStatement(sql)) {
              stmt.setObject(1, start);
              stmt.setObject(2, end);
              stmt.setQueryTimeout(25);
              try (var rs = stmt.executeQuery()) {
                while (rs.next())
                  result.add(
                      new Bin(
                          rs.getObject(1, LocalDate.class),
                          rs.getString(2),
                          Objects.toString(rs.getString(3), ""),
                          Objects.toString(rs.getString(4), ""),
                          rs.getString(5),
                          rs.getObject(6, Long.class),
                          rs.getLong(7)));
              }
            }
          }
          return result;
        });
  }
}
