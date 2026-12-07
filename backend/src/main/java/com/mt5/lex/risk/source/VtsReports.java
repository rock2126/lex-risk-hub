package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.reports.CsvRows;
import jakarta.servlet.http.HttpServletResponse;
import java.io.*;
import java.time.Instant;
import java.time.LocalDate;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/vts")
public class VtsReports {
  private final NamedParameterJdbcTemplate jdbc;
  private final DataMode mode;
  private final VtsTradingReader reader;

  public VtsReports(NamedParameterJdbcTemplate jdbc, DataMode mode, VtsTradingReader reader) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.reader = reader;
  }

  private record Report(String sql, String order) {}

  private Report report(String kind, ReportDates dates, Map<String, Object> params) {
    if (dates.specified()
        && !Set.of("deals", "closed", "daily", "pnl", "company-pnl", "clients").contains(kind))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Date filter unavailable");
    String positions =
        "SELECT payload->>'$.positionId' AS positionId,account_login AS"
            + " login,symbol,payload->>'$.side' AS side,CAST(payload->>'$.lots' AS DECIMAL(28,8))"
            + " AS lots,payload->>'$.priceOpen' AS priceOpen,payload->>'$.openTimeUtc' AS"
            + " openTimeUtc,payload->>'$.marginType' AS marginType FROM source_snapshot WHERE"
            + " source_id=102 AND kind='position'";
    String trades =
        """
SELECT event_id AS eventId,account_login AS login,symbol,observed_at AS timeUtc,kind,payload->>'$.ticket' AS ticket,
    payload->>'$.positionId' AS positionId,payload->>'$.currency' AS currency,payload->>'$.side' AS side,
    CAST(payload->>'$.lots' AS DECIMAL(28,8)) AS lots,
    CAST(NULLIF(payload->>'$.profit','null') AS DECIMAL(28,8)) AS profit,
    CAST(NULLIF(payload->>'$.commission','null') AS DECIMAL(28,8)) AS commission,
    CAST(NULLIF(payload->>'$.swap','null') AS DECIMAL(28,8)) AS swap
FROM live_observation WHERE source_id=102 AND kind IN ('open','close')
"""
            + dates.vts(params);
    return switch (kind) {
      case "accounts" ->
          new Report(
              "SELECT account_login AS login,payload->>'$.group' AS"
                  + " groupName,payload->>'$.currency' AS currency,payload->>'$.balance' AS"
                  + " balance,payload->>'$.margin' AS margin,payload->>'$.isolatedMargin' AS"
                  + " isolatedMargin FROM source_snapshot WHERE source_id=102 AND kind='account'",
              "login");
      case "positions" -> new Report(positions, "positionId");
      case "exposure" ->
          new Report(
              "SELECT symbol,SUM(IF(side='buy',lots,0)) AS buyLots,SUM(IF(side='sell',lots,0)) AS"
                  + " sellLots,SUM(IF(side='buy',lots,-lots)) AS netLots FROM ("
                  + positions
                  + ") p GROUP BY symbol",
              "symbol");
      case "deals", "closed" ->
          new Report(
              trades + (kind.equals("closed") ? " AND kind='close'" : ""),
              "timeUtc DESC,eventId DESC");
      case "pnl", "company-pnl", "daily", "clients" -> {
        String bucket =
            switch (kind) {
              case "daily" -> "DATE(timeUtc)";
              case "clients" -> "login";
              default -> "symbol";
            };
        String label = kind.equals("daily") ? "day" : bucket;
        boolean company = kind.equals("company-pnl");
        String net =
            (company ? "-" : "")
                + "SUM(COALESCE(profit,0)+COALESCE(commission,0)+COALESCE(swap,0))";
        String metric = company ? "companyClosedPnl" : "netProfit";
        yield new Report(
            "SELECT "
                + bucket
                + " AS "
                + label
                + ",currency,COUNT(*) AS deals,SUM(lots) lots,SUM(profit) profit,SUM(commission)"
                + " commission,SUM(swap) swap,"
                + net
                + " AS "
                + metric
                + " FROM ("
                + trades
                + ") t WHERE kind='close' GROUP BY "
                + bucket
                + ",currency",
            kind.equals("daily") ? "day DESC,currency" : "currency," + metric + " DESC," + label);
      }
      default -> throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    };
  }

  record FeedTime(Instant collectedAt, Instant latestTradeAt) {}

  private FeedTime requireLiveSource() {
    mode.require("LIVE");
    if (!reader.configured())
      throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "VTS 交易库尚未配置");
    return jdbc.queryForObject(
        "SELECT last_success_at,source_as_of,last_error FROM risk_source WHERE id=102",
        Map.of(),
        (rs, index) -> {
          var collected = rs.getTimestamp("last_success_at");
          if (collected == null || rs.getString("last_error") != null)
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "VTS 采集暂不可用");
          var latest = rs.getTimestamp("source_as_of");
          return new FeedTime(collected.toInstant(), latest == null ? null : latest.toInstant());
        });
  }

  private Report filtered(
      String kind, String login, String symbol, ReportDates dates, Map<String, Object> params) {
    if (!login.matches("[0-9]{0,20}") || symbol.length() > 128)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
    var report = report(kind, dates, params);
    String sql = "SELECT * FROM (" + report.sql() + ") report WHERE 1=1";
    if (!login.isEmpty()) {
      if (!Set.of("accounts", "positions", "deals", "closed", "clients").contains(kind))
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
      params.put("login", login);
      sql += " AND login=:login";
    }
    if (!symbol.isEmpty()) {
      if (!Set.of("positions", "deals", "closed", "pnl", "company-pnl", "exposure").contains(kind))
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
      params.put("symbol", symbol);
      sql += " AND symbol=:symbol";
    }
    return new Report(sql, report.order());
  }

  @GetMapping("/{kind}")
  @Transactional(readOnly = true)
  public Map<String, Object> page(
      @PathVariable String kind,
      @RequestParam(defaultValue = "") String login,
      @RequestParam(defaultValue = "") String symbol,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    if (page < 1 || size < 1 || size > 200)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
    var feed = requireLiveSource();
    var params = new HashMap<String, Object>();
    var report = filtered(kind, login, symbol, new ReportDates(from, to), params);
    var total =
        jdbc.queryForObject(
            "SELECT COUNT(*) FROM (" + report.sql() + ") filtered", params, Long.class);
    params.put("size", size);
    params.put("offset", (long) (page - 1) * size);
    var rows =
        jdbc.queryForList(
            report.sql() + " ORDER BY " + report.order() + " LIMIT :size OFFSET :offset", params);
    return Map.of(
        "rows", rows, "total", total, "serverZone", "UTC", "readAt", Instant.now(), "feed", feed);
  }

  @GetMapping("/{kind}/csv")
  @Transactional(readOnly = true)
  public void csv(
      @PathVariable String kind,
      @RequestParam(defaultValue = "") String login,
      @RequestParam(defaultValue = "") String symbol,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to,
      HttpServletResponse response) {
    requireLiveSource();
    var params = new HashMap<String, Object>();
    var report = filtered(kind, login, symbol, new ReportDates(from, to), params);
    jdbc.query(
        report.sql() + " ORDER BY " + report.order(),
        params,
        (org.springframework.jdbc.core.ResultSetExtractor<Void>)
            rs -> {
              try {
                CsvRows.write(response, "vts-" + kind, rs);
              } catch (IOException e) {
                throw new UncheckedIOException(e);
              }
              return null;
            });
  }
}
