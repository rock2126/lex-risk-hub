package com.mt5.lex.risk.reports;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** One predicate for the table, row count and full export. All user values are bound parameters. */
public record ReportFilter(
    String server,
    String platform,
    String login,
    String symbol,
    String group,
    LocalDate from,
    LocalDate to,
    String scope,
    String category,
    String keyword,
    String direction,
    String currency,
    String name,
    String comment,
    String commentNot,
    String kind,
    String groups,
    String book,
    LocalDate openFrom,
    LocalDate openTo,
    String holdOp,
    Integer holdSecs,
    LocalDateTime fromAt,
    LocalDateTime toAt,
    Boolean serverClock) {

  private static final Map<String, String> HOLD_OPERATORS =
      Map.of("lt", "<", "le", "<=", "eq", "=", "ge", ">=", "gt", ">");

  public ReportFilter {
    if (fromAt != null && toAt != null && fromAt.isAfter(toAt)) throw bad("Invalid time range");
    if (reversed(from, to) || reversed(openFrom, openTo)) throw bad("Invalid date range");
    if (present(holdOp) != (holdSecs != null)
        || holdSecs != null && (holdSecs < 0 || !HOLD_OPERATORS.containsKey(holdOp)))
      throw bad("Invalid holding time comparison");
    if (present(book) && !List.of("a", "b", "hybrid", "unruled").contains(book))
      throw bad("Invalid book");
  }

  String conditions(Map<String, Object> params) {
    var sql = new Predicates(params);
    sql.exact("payload->>'$.scopeKey'", "scopeKey", scope);
    if (present(category)) {
      var expr = "payload->>'$.category'";
      sql.where
          .append(" AND (")
          .append(expr)
          .append("=:category OR ")
          .append(expr)
          .append(" LIKE :subCategory ESCAPE '!')");
      params.put("category", category);
      params.put(
          "subCategory",
          category.replace("!", "!!").replace("%", "!%").replace("_", "!_")
              + Character.toString(92)
              + "%");
    }
    sql.exact("payload->>'$.platform'", "platform", platform);
    sql.exact("server_name", "server", server);
    sql.in("account_login", "logins", login);
    sql.in("group_name", "groups", groups);
    if (present(group)) sql.mask("group_name", "groupMask", group);
    if (present(symbol)) {
      // Preserve the console's exact single-symbol lookup. Wildcards select suffixed contracts.
      sql.any("symbolFilter", symbol, p -> "symbol LIKE :" + p + " ESCAPE '!'", ReportFilter::mask);
    }
    sql.range("event_day", "event", from, to);
    if ((fromAt != null || toAt != null)
        && !(params.containsKey("liveBalance") && Boolean.TRUE.equals(serverClock))) {
      String instant = "CAST(LEFT(payload->>'$.dealTimeUtc',26) AS DATETIME(6))";
      if (fromAt != null) {
        sql.where.append(" AND ").append(instant).append(">=:fromAt");
        params.put("fromAt", fromAt);
      }
      if (toAt != null) {
        sql.where.append(" AND ").append(instant).append("<=:toAt");
        params.put("toAt", toAt);
      }
    }
    sql.contains("CAST(payload AS CHAR)", "keyword", keyword);
    sql.exact("payload->>'$.direction'", "direction", direction);
    sql.exact("payload->>'$.kind'", "kind", kind);
    sql.in("COALESCE(payload->>'$.currency',payload->>'$.ccy')", "currencies", currency);
    sql.contains("payload->>'$.name'", "clientName", name);
    sql.comments("includeComment", comment, false);
    sql.comments("excludeComment", commentNot, true);
    sql.range(
        "LEFT(COALESCE(payload->>'$.openTimeUtc',payload->>'$.openTime'),10)",
        "opened",
        openFrom,
        openTo);
    if (present(book)) {
      // This classification belongs to the frozen demo. Live routing has its own source of truth.
      sql.exact(
          params.containsKey("liveBalance")
              ? "book_group"
              : "CASE UPPER(SUBSTRING_INDEX(group_name,CHAR(92),-1)) WHEN 'A' THEN 'a' WHEN 'VIP'"
                  + " THEN 'hybrid' WHEN 'H' THEN 'hybrid' ELSE 'b' END",
          "book",
          book);
    }
    if (holdSecs != null) {
      // Truncate excess fractional precision to MySQL DATETIME(6); retain subsecond comparisons.
      String opened = "CAST(LEFT(payload->>'$.openTimeUtc',26) AS DATETIME(6))";
      String closed = "CAST(LEFT(payload->>'$.closeTimeUtc',26) AS DATETIME(6))";
      String seconds = "TIMESTAMPDIFF(MICROSECOND," + opened + "," + closed + ") / 1000000";
      sql.where
          .append(" AND ")
          .append("eq".equals(holdOp) ? "FLOOR(" + seconds + ")" : seconds)
          .append(HOLD_OPERATORS.get(holdOp))
          .append(":seconds");
      params.put("seconds", holdSecs);
    }
    return sql.where.toString();
  }

  private static boolean reversed(LocalDate start, LocalDate end) {
    return start != null && end != null && start.isAfter(end);
  }

  private static boolean present(String value) {
    return value != null && !value.isBlank();
  }

  private static String mask(String text) {
    return text.replace("!", "!!")
        .replace("%", "!%")
        .replace("_", "!_")
        .replace("*", "%")
        .replace("?", "_");
  }

  private static List<String> values(String value) {
    if (!present(value)) return List.of();
    if (value.length() > 4000) throw bad("Filter is too long");
    var list =
        Arrays.stream(value.split("[,，\\x01]"))
            .map(String::strip)
            .filter(ReportFilter::present)
            .distinct()
            .toList();
    if (list.size() > 100 || list.isEmpty()) throw bad("Invalid filter selection");
    return list;
  }

  private static ResponseStatusException bad(String reason) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, reason);
  }

  private static final class Predicates {
    private final StringBuilder where =
        new StringBuilder(" WHERE dataset=:dataset AND section_name=:section");
    private final Map<String, Object> params;

    Predicates(Map<String, Object> params) {
      this.params = params;
    }

    void exact(String column, String key, String value) {
      if (present(value)) {
        where.append(" AND ").append(column).append("=:").append(key);
        params.put(key, value.strip());
      }
    }

    void in(String column, String key, String value) {
      var list = values(value);
      if (list.isEmpty()) return;
      where.append(" AND ").append(column).append(" IN (:").append(key).append(")");
      params.put(key, list);
    }

    void mask(String column, String key, String value) {
      where.append(" AND ").append(column).append(" LIKE :").append(key).append(" ESCAPE '!'");
      params.put(key, ReportFilter.mask(value.strip()));
    }

    void contains(String column, String key, String value) {
      if (!present(value)) return;
      where
          .append(" AND LOCATE(LOWER(:")
          .append(key)
          .append("),LOWER(")
          .append(column)
          .append("))>0");
      params.put(key, value.strip());
    }

    void range(String column, String prefix, LocalDate start, LocalDate end) {
      if (start != null) {
        where.append(" AND ").append(column).append(">=:").append(prefix).append("From");
        params.put(prefix + "From", start.toString());
      }
      if (end != null) {
        where.append(" AND ").append(column).append("<=:").append(prefix).append("To");
        params.put(prefix + "To", end.toString());
      }
    }

    void comments(String prefix, String value, boolean exclude) {
      if (!present(value)) return;
      if (exclude) where.append(" AND NOT");
      else where.append(" AND");
      alternatives(
          prefix,
          values(value),
          p -> "LOCATE(LOWER(:" + p + "),LOWER(COALESCE(payload->>'$.comment','')))>0",
          Function.identity());
    }

    void any(
        String prefix,
        String value,
        Function<String, String> clause,
        Function<String, String> convert) {
      where.append(" AND");
      alternatives(prefix, values(value), clause, convert);
    }

    void alternatives(
        String prefix,
        List<String> list,
        Function<String, String> clause,
        Function<String, String> convert) {
      var terms = new java.util.ArrayList<String>();
      for (int i = 0; i < list.size(); i++) {
        String key = prefix + i;
        terms.add(clause.apply(key));
        params.put(key, convert.apply(list.get(i)));
      }
      where.append(" (").append(String.join(" OR ", terms)).append(")");
    }
  }
}
