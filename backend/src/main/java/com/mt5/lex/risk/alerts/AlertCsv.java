package com.mt5.lex.risk.alerts;

import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Locale;

final class AlertCsv {
  private static final List<String> FIELDS =
      List.of(
          "id",
          "sourceName",
          "priority",
          "platform",
          "ruleTypeName",
          "ruleName",
          "tradeAccount",
          "accountName",
          "groupName",
          "symbol",
          "currency",
          "valueText",
          "summary",
          "occurredAt",
          "serverTime",
          "serverZone",
          "status",
          "assignee",
          "handledBy",
          "handledAt",
          "note");
  private static final String HEADER =
      "Alert ID,Data Source,Priority,Platform,Rule Type,Rule Name,Trade Account,Account"
          + " Name,Group,Symbol,Currency,Value,Summary,Trigger Time (UTC+0),Data Source Server"
          + " Time,Server Time Zone,Status,Assignee,Handled By,Handled At,Note";

  private AlertCsv() {}

  static void write(HttpServletResponse response, ResultSet rows) throws SQLException, IOException {
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"alerts.csv\"");
    var out = response.getWriter();
    out.print('\ufeff');
    out.print(HEADER);
    while (rows.next()) {
      out.print("\r\n");
      for (int i = 0; i < FIELDS.size(); i++) {
        if (i > 0) out.print(',');
        String key = FIELDS.get(i);
        String value = rows.getString(key);
        if (value == null || value.isEmpty()) continue;
        value =
            switch (key) {
              case "priority" ->
                  value.substring(0, 1).toUpperCase(Locale.ROOT) + value.substring(1);
              case "serverTime", "handledAt", "occurredAt" ->
                  value.replace('T', ' ').substring(0, Math.min(value.length(), 19));
              default -> value;
            };
        String trimmed = value.stripLeading();
        if ("\t\r".indexOf(value.charAt(0)) >= 0
            || (!trimmed.isEmpty() && "=+@-".indexOf(trimmed.charAt(0)) >= 0)) value = "'" + value;
        if (value.contains(",")
            || value.contains("\"")
            || value.contains("\n")
            || value.contains("\r")) value = "\"" + value.replace("\"", "\"\"") + "\"";
        out.print(value);
      }
    }
  }
}
