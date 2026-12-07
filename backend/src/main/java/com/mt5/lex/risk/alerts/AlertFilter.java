package com.mt5.lex.risk.alerts;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.Map;
import java.util.Set;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

public record AlertFilter(
    String status,
    String keyword,
    Long source,
    Integer ruleType,
    Long alertId,
    String login,
    String symbol,
    String priority,
    LocalDate from,
    LocalDate to,
    String product,
    String platform,
    String ruleName,
    LocalDateTime after,
    LocalDateTime before) {
  static final Set<String> STATUSES = Set.of("pending", "viewed", "handled", "ignored");

  public AlertFilter {
    if (status != null && !status.isEmpty() && !STATUSES.contains(status)
        || from != null && to != null && from.isAfter(to)
        || after != null && before != null && after.isAfter(before))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid alert filter");
  }

  static AlertFilter account(long source, String login) {
    return new AlertFilter(
        null, null, source, null, null, login, null, null, null, null, null, null, null, null,
        null);
  }

  static AlertFilter dateRange(LocalDate from, LocalDate to) {
    return new AlertFilter(
        null, null, null, null, null, null, null, null, from, to, null, null, null, null, null);
  }

  String conditions(Map<String, Object> args) {
    var sql = new StringBuilder(" WHERE data_mode=:mode");
    equal(sql, args, "source_id", "source", source);
    equal(sql, args, "rule_type", "ruleType", ruleType);
    equal(sql, args, "id", "alertId", alertId);
    equal(sql, args, "priority", "priority", priority);
    if (login != null && !login.isBlank()) {
      sql.append(" AND (trade_account=:login OR account_login=:login)");
      args.put("login", login.strip());
    }
    equal(sql, args, "product", "product", product);
    equal(sql, args, "platform", "platform", platform);
    if (ruleName != null && !ruleName.isBlank()) {
      sql.append(" AND LOCATE(:ruleName,rule_name)>0");
      args.put("ruleName", ruleName.strip());
    }
    if (symbol != null && !symbol.isBlank()) {
      sql.append(" AND LOCATE(:symbol,symbol)>0");
      args.put("symbol", symbol.strip());
    }
    if (keyword != null && !keyword.isBlank()) {
      sql.append(
          " AND (LOCATE(:keyword,summary)>0 OR LOCATE(:keyword,symbol)>0 OR"
              + " account_login=:keyword)");
      args.put("keyword", keyword.strip());
    }
    if (from != null) {
      sql.append(" AND occurred_at>=:start");
      args.put("start", from.atStartOfDay());
    }
    if (to != null) {
      sql.append(" AND occurred_at<:end");
      args.put("end", to.plusDays(1).atStartOfDay());
    }
    if (after != null) {
      sql.append(" AND occurred_at>=:after");
      args.put("after", after);
    }
    if (before != null) {
      sql.append(" AND occurred_at<:before");
      args.put("before", before);
    }
    return sql.toString();
  }

  String selectedQueue(Map<String, Object> args) {
    if (status == null || status.isEmpty()) return "";
    args.put("status", status);
    return " AND status=:status";
  }

  private static void equal(
      StringBuilder sql, Map<String, Object> args, String column, String key, Object value) {
    if (value == null || value instanceof String s && s.isBlank()) return;
    sql.append(" AND ").append(column).append("=:").append(key);
    args.put(key, value instanceof String s ? s.strip() : value);
  }
}
