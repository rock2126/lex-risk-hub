package com.mt5.lex.risk.reports;

import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.sql.*;
import java.util.ArrayList;

public final class CsvRows {
  private CsvRows() {}

  /** A single result set keeps totals and row order stable throughout an export. */
  public static void write(HttpServletResponse response, String file, ResultSet rows)
      throws SQLException, IOException {
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader("Content-Disposition", "attachment; filename=\"" + file + ".csv\"");
    var writer = response.getWriter();
    writer.print('\ufeff');
    var meta = rows.getMetaData();
    var header = new ArrayList<String>();
    for (int i = 1; i <= meta.getColumnCount(); i++)
      header.add(ReportController.quote(meta.getColumnLabel(i)));
    writer.print(String.join(",", header) + "\r\n");
    while (rows.next()) {
      for (int i = 1; i <= meta.getColumnCount(); i++) {
        if (i > 1) writer.print(',');
        int type = meta.getColumnType(i);
        String value;
        if (type == Types.DECIMAL || type == Types.NUMERIC) {
          var amount = rows.getBigDecimal(i);
          value = amount == null ? null : amount.toPlainString();
        } else {
          value = rows.getString(i);
        }
        if (value != null) {
          boolean numeric =
              switch (type) {
                case Types.TINYINT,
                        Types.SMALLINT,
                        Types.INTEGER,
                        Types.BIGINT,
                        Types.DECIMAL,
                        Types.NUMERIC,
                        Types.FLOAT,
                        Types.REAL,
                        Types.DOUBLE ->
                    true;
                default -> false;
              };
          writer.print(numeric ? value : ReportController.quote(value));
        }
      }
      writer.print("\r\n");
    }
  }
}
