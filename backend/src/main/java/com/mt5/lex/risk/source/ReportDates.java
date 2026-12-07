package com.mt5.lex.risk.source;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Inclusive trading dates, interpreted in the time zone of the selected ledger. */
record ReportDates(LocalDate from, LocalDate to) {
  ReportDates {
    if ((from != null && (from.getYear() < 1000 || from.getYear() > 9998))
        || (to != null && (to.getYear() < 1000 || to.getYear() > 9998))
        || (from != null && to != null && from.isAfter(to))) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid date range");
    }
  }

  boolean specified() {
    return from != null || to != null;
  }

  /** Both VTS archives store the business date assigned by their writer. */
  String archiveDays(String column, List<Object> parameters) {
    String sql = "";
    if (from != null) {
      sql += " AND " + column + ">=?";
      parameters.add(from.toString());
    }
    if (to != null) {
      sql += " AND " + column + "<=?";
      parameters.add(to.toString());
    }
    return sql;
  }

  String mt5(List<Object> parameters) {
    String sql = "";
    if (from != null) {
      sql += " AND t.TimeMsc>=?";
      parameters.add(from.atStartOfDay());
    }
    if (to != null) {
      sql += " AND t.TimeMsc<?";
      parameters.add(to.plusDays(1).atStartOfDay());
    }
    return sql;
  }

  String vts(Map<String, Object> parameters) {
    String sql = "";
    if (from != null) {
      sql += " AND observed_at>=:fromDate";
      parameters.put("fromDate", from.atStartOfDay());
    }
    if (to != null) {
      sql += " AND observed_at<:endDate";
      parameters.put("endDate", to.plusDays(1).atStartOfDay());
    }
    return sql;
  }
}
