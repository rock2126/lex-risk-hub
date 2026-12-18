package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

abstract class TradingLedgerReports {
  protected final Mt5SnapshotDatabase db;
  private final DataMode mode;
  private final String filenamePrefix;

  TradingLedgerReports(Mt5SnapshotDatabase db, DataMode mode, String filenamePrefix) {
    this.db = db;
    this.mode = mode;
    this.filenamePrefix = filenamePrefix;
  }

  protected abstract Report report(
      Connection conn, String kind, ReportDates dates, List<Object> params) throws SQLException;

  protected record Report(String sql, String order, boolean login, boolean symbol) {}

  @GetMapping("/{kind}")
  public Map<String, Object> page(
      @PathVariable String kind,
      @RequestParam(defaultValue = "") String login,
      @RequestParam(defaultValue = "") String symbol,
      @RequestParam(defaultValue = "") List<String> groups,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    mode.require("LIVE");
    mode.requireSource(103);
    db.requireActive();
    if (page < 1
        || size < 1
        || size > 200
        || !login.matches("[0-9]{0,20}")
        || symbol.length() > 128)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid snapshot filters");
    return db.read(
        conn -> {
          var params = new ArrayList<Object>();
          Report report = report(conn, kind, new ReportDates(from, to), params);
          String where = filter(report, kind, login, symbol, groups, params);
          Object count =
              TradingDatabase.rows(conn, "SELECT COUNT(*) total" + where, params.toArray())
                  .get(0)
                  .get("total");
          params.add(size);
          params.add((long) (page - 1) * size);
          var rows =
              TradingDatabase.rows(
                  conn,
                  "SELECT *" + where + " ORDER BY " + report.order() + " LIMIT ? OFFSET ?",
                  params.toArray());
          return Map.of(
              "rows",
              rows,
              "total",
              Long.parseLong(count.toString()),
              "serverZone",
              db.zone().getId(),
              "readAt",
              Instant.now());
        });
  }

  private String filter(
      Report report,
      String kind,
      String login,
      String symbol,
      List<String> groups,
      List<Object> params) {
    String where = " FROM (" + report.sql() + ") report WHERE 1=1";
    if (!login.isBlank()) {
      if (!report.login()) throw badFilter();
      where += " AND login=?";
      params.add(login);
    }
    if (!symbol.isBlank()) {
      if (!report.symbol()) throw badFilter();
      where += " AND symbol=?";
      params.add(symbol);
    }
    if (!groups.isEmpty()) {
      if (!kind.equals("closed")) throw badFilter();
      where +=
          " AND EXISTS(SELECT 1 FROM mt5_users u WHERE u.Login=report.login AND u.`Group` IN ("
              + String.join(",", Collections.nCopies(groups.size(), "?"))
              + "))";
      params.addAll(groups);
    }
    return where;
  }

  @GetMapping("/{kind}/csv")
  public void csv(
      @PathVariable String kind,
      @RequestParam(defaultValue = "") String login,
      @RequestParam(defaultValue = "") String symbol,
      @RequestParam(defaultValue = "") List<String> groups,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      jakarta.servlet.http.HttpServletResponse response) {
    mode.require("LIVE");
    mode.requireSource(103);
    db.requireActive();
    if (!login.matches("[0-9]{0,20}") || symbol.length() > 128) throw badFilter();
    db.read(
        conn -> {
          var params = new ArrayList<Object>();
          var report = report(conn, kind, new ReportDates(from, to), params);
          String query =
              "SELECT *"
                  + filter(report, kind, login, symbol, groups, params)
                  + " ORDER BY "
                  + report.order();
          try (var ps = conn.prepareStatement(query)) {
            for (int i = 0; i < params.size(); i++) ps.setObject(i + 1, params.get(i));
            ps.setFetchSize(Integer.MIN_VALUE);
            ps.setQueryTimeout(120);
            try (var rs = ps.executeQuery()) {
              com.mt5.lex.risk.reports.CsvRows.write(response, filenamePrefix + "-" + kind, rs);
            } catch (java.io.IOException e) {
              throw new java.io.UncheckedIOException(e);
            }
          }
          return null;
        });
  }

  protected ResponseStatusException badFilter() {
    return new ResponseStatusException(
        HttpStatus.BAD_REQUEST, "Filter unavailable for this report");
  }
}
