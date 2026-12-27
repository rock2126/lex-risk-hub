package com.mt5.lex.risk.reports;

import tools.jackson.databind.JsonNode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.security.ConsoleIdentity;
import com.mt5.lex.risk.source.LiveBalanceLedger;
import jakarta.servlet.http.HttpServletResponse;
import java.io.*;
import java.sql.ResultSet;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports")
public class ReportController {
  private final com.mt5.lex.risk.DataMode mode;

  public record Section(String dataset, String name, JsonNode fields) {}

  public record Page(List<JsonNode> rows, long total, int page, int size) {}

  private final NamedParameterJdbcTemplate jdbc;
  private final JsonValues json;
  private final LiveBalanceLedger balance;
  private final DemoTradeCache<Long> positionCounts;

  public ReportController(
      com.mt5.lex.risk.DataMode mode,
      NamedParameterJdbcTemplate jdbc,
      JsonValues json,
      LiveBalanceLedger balance) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.json = json;
    this.balance = balance;
    this.positionCounts = new DemoTradeCache<>(jdbc.getJdbcTemplate());
  }

  @GetMapping
  public List<Section> catalog(@AuthenticationPrincipal ConsoleIdentity viewer) {
    mode.require("DEMO");
    return jdbc.query(
        "SELECT dataset,section_name,fields FROM report_section ORDER BY dataset,section_name",
        (rs, i) -> new Section(rs.getString(1), rs.getString(2), json.parse(rs.getString(3))))
        .stream().filter(section -> viewer.menus().contains(section.dataset())).toList();
  }

  @GetMapping("/scope-options")
  public List<Map<String, Object>> scopeOptions() {
    mode.require("DEMO");
    return jdbc.getJdbcTemplate().queryForList("""
        SELECT payload->>'$.server' AS server, payload->>'$.group' AS `group`,
               payload->>'$.scopeBook' AS scopeBook
        FROM report_row WHERE dataset='hub-risk' AND section_name='totals-scoped' ORDER BY id
        """);
  }

  public record Category(String path, long symbols) {}

  @GetMapping("/products/{source}/categories")
  public List<Category> productCategories(@PathVariable long source) {
    mode.require("DEMO");
    mode.requireSource(source);
    return jdbc.query(
        """
        SELECT payload->>'$.category' AS path,COUNT(*) AS symbols FROM report_row
        WHERE dataset='products' AND section_name=:source GROUP BY path ORDER BY path
        """,
        Map.of("source", String.valueOf(source)),
        (rs, i) -> new Category(rs.getString(1), rs.getLong(2)));
  }

  @Transactional(readOnly = true)
  @GetMapping("/{dataset}/{section}")
  public Page page(
      @PathVariable String dataset,
      @PathVariable String section,
      @ModelAttribute ReportFilter filter,
      @RequestParam(defaultValue = "") String sort,
      @RequestParam(defaultValue = "asc") String directionOrder,
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "50") int size) {
    if (page < 1 || size < 1 || size > 2000)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid report page");
    var params = new HashMap<String, Object>();
    params.put("dataset", dataset);
    params.put("section", section);
    params.put("limit", size);
    params.put("offset", (long) (page - 1) * size);
    if (isLiveBalance(dataset, section))
      return balance.read(
          filter,
          params,
          (db, table) ->
              readPage(
                  db,
                  table,
                  filter,
                  params,
                  LiveBalanceLedger.FIELDS,
                  sort,
                  directionOrder,
                  page,
                  size));
    mode.require("DEMO");
    return readPage(
        jdbc, "report_row", filter, params, fields(params), sort, directionOrder, page, size);
  }

  private boolean isLiveBalance(String dataset, String section) {
    return mode.name().equals("LIVE") && dataset.equals("hub-balance") && section.equals("rows");
  }

  private Page readPage(
      NamedParameterJdbcTemplate db,
      String table,
      ReportFilter filter,
      Map<String, Object> params,
      JsonNode fields,
      String sort,
      String directionOrder,
      int page,
      int size) {
    String order = orderBy(fields, sort, directionOrder, params);
    String where = filter.conditions(params);
    String countSql = "SELECT COUNT(*) FROM " + table + where;
    // Only frozen position sections share counts across page sizes and sort orders.
    // Keep the full filter SQL and its bound values, including list and date predicates.
    boolean frozen = table.equals("report_row") && (
        ("positions".equals(params.get("section"))
            && Set.of("hub-open", "hub-report").contains(params.get("dataset")))
        || ("rows".equals(params.get("section")) && "hub-eodpos".equals(params.get("dataset"))));
    long count;
    if (frozen) {
      var scope = new HashMap<>(params);
      scope.keySet().removeAll(Set.of("limit", "offset", "sortPath"));
      count = positionCounts.get(countSql, scope, () -> db.queryForObject(countSql, scope, Long.class));
    } else {
      count = db.queryForObject(countSql, params, Long.class);
    }
    String payload = projection(params);
    String source = " FROM " + table + where + order + " LIMIT :limit OFFSET :offset";
    // A covering scan skips old tickets without loading their JSON. Preserve the same
    // timestamp/id order outside the derived table. Keep small pages on the direct plan.
    if (frozen && closedPositions(params) && order.equals(CLOSE_ORDER)
        && (long) (page - 1) * size >= Math.max(1000, size * 4)) {
      source = " FROM (SELECT id AS page_id" + source
          + ") selected JOIN report_row r ON r.id=selected.page_id" + order;
    }
    var rows =
        db.query(
            "SELECT " + payload + source,
            params,
            (rs, i) -> json.parse(rs.getString(1)));
    return new Page(rows, count, page, size);
  }

  @Transactional(readOnly = true)
  @GetMapping("/{dataset}/{section}/csv")
  public void csv(
      @PathVariable String dataset,
      @PathVariable String section,
      @ModelAttribute ReportFilter filter,
      @RequestParam(defaultValue = "") String sort,
      @RequestParam(defaultValue = "asc") String directionOrder,
      @RequestParam(defaultValue = "fields") String layout,
      HttpServletResponse response)
      throws IOException {
    var params = new HashMap<String, Object>();
    params.put("dataset", dataset);
    params.put("section", section);
    if (isLiveBalance(dataset, section)) {
      balance.read(
          filter,
          params,
          (db, table) -> {
            try {
              exportRows(
                  db,
                  table,
                  dataset,
                  section,
                  filter,
                  params,
                  LiveBalanceLedger.FIELDS,
                  sort,
                  directionOrder,
                  layout,
                  response);
            } catch (IOException e) {
              throw new UncheckedIOException(e);
            }
            return null;
          });
      return;
    }
    mode.require("DEMO");
    exportRows(
        jdbc,
        "report_row",
        dataset,
        section,
        filter,
        params,
        fields(params),
        sort,
        directionOrder,
        layout,
        response);
  }

  private void exportRows(
      NamedParameterJdbcTemplate db,
      String table,
      String dataset,
      String section,
      ReportFilter filter,
      Map<String, Object> params,
      JsonNode fields,
      String sort,
      String directionOrder,
      String layout,
      HttpServletResponse response)
      throws IOException {
    String order = orderBy(fields, sort, directionOrder, params);
    String where = filter.conditions(params);
    response.setContentType("text/csv;charset=utf-8");
    response.setHeader(
        "Content-Disposition", "attachment; filename=\"" + dataset + "-" + section + ".csv\"");
    var writer = response.getWriter();
    writer.print('\ufeff');
    List<String> columns = new ArrayList<>();
    fields.forEach(field -> columns.add(field.asText()));
    if (closedPositions(params) && !columns.contains("holdingSeconds")) columns.add("holdingSeconds");
    var trade = layout.equals("console") ? TradeCsv.forSection(dataset, section) : null;
    var dealer = layout.equals("console") ? DealerCsv.forSection(dataset, section) : null;
    if (dealer != null) {
      writer.print(dealer.header());
    } else if (trade == null) {
      writer.print(
          String.join(",", columns.stream().map(ReportController::quote).toList()) + "\r\n");
    } else {
      writer.print(trade.header());
    }
    int[] rank = {0};
    db.query(
        "SELECT " + projection(params) + " FROM " + table + where + order,
        params,
        (RowCallbackHandler)
            (ResultSet rs) -> {
              var row = json.parse(rs.getString(1));
              if (dealer != null) {
                writer.print("\r\n" + dealer.row(row, ++rank[0]));
                return;
              }
              if (trade != null) {
                writer.print("\r\n" + trade.row(row));
                return;
              }
              var cells = new ArrayList<String>();
              for (String key : columns) {
                var value = row.path(key);
                cells.add(
                    value.isNumber()
                        ? value.asText()
                        : quote(value.isContainer() ? value.toString() : value.asText("")));
              }
              writer.print(String.join(",", cells) + "\r\n");
            });
  }

  private static boolean closedPositions(Map<String, Object> params) {
    return "hub-report".equals(params.get("dataset")) && "positions".equals(params.get("section"));
  }

  private static String projection(Map<String, Object> params) {
    return closedPositions(params)
        ? "JSON_SET(payload,'$.holdingSeconds'," + HOLDING_SECONDS + ")" : "payload";
  }

  private static final String HOLDING_SECONDS =
      "TIMESTAMPDIFF(SECOND,CAST(LEFT(payload->>'$.openTimeUtc',26) AS DATETIME(6)),"
          + "CAST(LEFT(payload->>'$.closeTimeUtc',26) AS DATETIME(6)))";

  private static final String CLOSE_ORDER = " ORDER BY report_time_key DESC,id";

  private static String orderBy(
      JsonNode fields, String sort, String direction, Map<String, Object> args) {
    boolean balance =
        "hub-balance".equals(args.get("dataset")) && "rows".equals(args.get("section"));
    if (sort.isEmpty()) {
      if (!balance) return " ORDER BY id";
      sort = "dealTimeUtc";
      direction = "desc";
    }
    if ("holdingSeconds".equals(sort) && "hub-report".equals(args.get("dataset"))
        && "positions".equals(args.get("section"))
        && ("asc".equals(direction) || "desc".equals(direction))) {
      return " ORDER BY " + HOLDING_SECONDS + ("desc".equals(direction) ? " DESC" : " ASC") + ",id";
    }
    boolean valid = balance && "name".equals(sort);
    for (var field : fields)
      if (field.asText().equals(sort)) {
        valid = true;
        break;
      }
    if (!valid
        || !sort.matches("[A-Za-z0-9_]+")
        || !(direction.equals("asc") || direction.equals("desc")))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid sort");
    if ("desc".equals(direction)
        && ((closedPositions(args) && sort.equals("closeTimeUtc"))
            || (balance && !args.containsKey("liveBalance") && sort.equals("dealTimeUtc"))))
      return CLOSE_ORDER;
    args.put("sortPath", "$." + sort);
    String key = "JSON_EXTRACT(payload,:sortPath)";
    if (balance && (sort.equals("login") || sort.equals("dealId")))
      key = "CAST(JSON_UNQUOTE(" + key + ") AS DECIMAL(20,0))";
    return " ORDER BY " + key + (direction.equals("desc") ? " DESC" : " ASC") + ",id";
  }

  @GetMapping("/{dataset}/{section}/server-options")
  public List<String> serverOptions(@PathVariable String dataset, @PathVariable String section) {
    mode.require("DEMO");
    return jdbc.queryForList("SELECT DISTINCT server_name FROM report_row WHERE dataset=:dataset AND section_name=:section AND server_name<>'' ORDER BY server_name",Map.of("dataset",dataset,"section",section),String.class);
  }

  private JsonNode fields(Map<String, Object> params) {
    return jdbc
        .query(
            "SELECT fields FROM report_section WHERE dataset=:dataset AND section_name=:section",
            params,
            (rs, i) -> json.parse(rs.getString(1)))
        .stream()
        .findFirst()
        .orElseThrow(
            () -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Report section not found"));
  }

  static String quote(String value) {
    String trimmed = value.stripLeading();
    if (!trimmed.isEmpty() && "=+-@".indexOf(trimmed.charAt(0)) >= 0) value = "'" + value;
    return "\"" + value.replace("\"", "\"\"") + "\"";
  }
}
