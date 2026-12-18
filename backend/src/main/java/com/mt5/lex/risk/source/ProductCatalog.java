package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/**
 * Resolve a catalog by source identity: two brokers on one platform may list different contracts.
 */
@RestController
public class ProductCatalog {
  private final DataMode mode;
  private final JdbcTemplate jdbc;
  private final Mt5SnapshotDatabase mt5;
  private final Mt5SymbolDirectory paths;

  private record CachedProducts(Optional<List<Product>> products, long revision, Instant expires) {}

  private final Map<Long, CachedProducts> categoryCache = new ConcurrentHashMap<>();

  public ProductCatalog(
      DataMode mode, JdbcTemplate jdbc, Mt5SnapshotDatabase mt5, Mt5SymbolDirectory paths) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.mt5 = mt5;
    this.paths = paths;
  }

  public record Product(
      String symbol,
      String path,
      String category,
      Object digits,
      Object contractSize,
      String currencyProfit) {}

  public record Catalog(String origin, List<Product> products) {}

  @GetMapping("/api/reports/products/{source}/directory")
  public Catalog read(@PathVariable long source) {
    mode.requireSource(source);
    if (source == 103) mt5.catalogRevision();
    String intake =
        jdbc.queryForObject("SELECT intake FROM risk_source WHERE id=?", String.class, source);
    return read(source, mode.name(), intake);
  }

  // The caller supplies source identities selected for the current workspace. Collectors already
  // refresh native paths during intake, so engine batches never open an external catalog
  // connection.
  public Optional<List<Product>> categoryProducts(
      long source, String workspace, String intake, long revision, boolean engine) {
    boolean nativeCatalog = source == 103 && mt5.readyFor(revision);
    CachedProducts cached = categoryCache.get(source);
    if (cached != null && cached.revision() == revision && Instant.now().isBefore(cached.expires())
        && (engine || nativeCatalog))
      return cached.products();
    if (nativeCatalog && engine) {
      var directory = paths.paths();
      if (directory.isEmpty()) return Optional.empty();
      return Optional.of(
          directory.entrySet().stream()
              .map(entry -> productPath(entry.getKey(), entry.getValue()))
              .toList());
    }
    Optional<List<Product>> available;
    try {
      available = Optional.of(read(source, workspace, intake).products());
    } catch (ResponseStatusException error) {
      if (!nativeCatalog || !error.getStatusCode().equals(HttpStatus.SERVICE_UNAVAILABLE))
        throw error;
      // A disconnected broker must not hide the reachable product directories in this workspace.
      available = Optional.empty();
    }
    categoryCache.put(source, new CachedProducts(available, revision, Instant.now().plusSeconds(30)));
    return available;
  }

  private static Product productPath(String symbol, String path) {
    return new Product(symbol, path, parentPath(path), null, null, null);
  }

  private Catalog read(long source, String workspace, String intake) {
    if (workspace.equals("DEMO") && !"api".equals(intake))
      return new Catalog(
          "snapshot",
          jdbc.query(
              """
SELECT symbol,payload->>'$.path',payload->>'$.category',JSON_VALUE(payload,'$.digits' RETURNING UNSIGNED),
  JSON_VALUE(payload,'$.contractSize' RETURNING DECIMAL(28,8)),payload->>'$.currencyProfit'
FROM report_row WHERE dataset='products' AND section_name=? ORDER BY id
""",
              (rs, i) ->
                  new Product(
                      rs.getString(1),
                      rs.getString(2),
                      rs.getString(3),
                      rs.getObject(4),
                      rs.getBigDecimal(5),
                      rs.getString(6)),
              String.valueOf(source)));
    if (source == 103 && mt5.configured()) {
      long revision = mt5.revision();
      return new Catalog(
          "catalog",
          mt5.read(
              conn -> {
                paths.refresh(conn, revision);
                var directory = paths.paths();
                return TradingDatabase.rows(
                        conn,
                        "SELECT Symbol symbol,Digits digits,ContractSize"
                            + " contractSize,CurrencyProfit currencyProfit FROM mt5_symbols ORDER"
                            + " BY Symbol")
                    .stream()
                    .map(
                        row -> {
                          String symbol = (String) row.get("symbol");
                          String path = directory.get(symbol);
                          return product(row, path, parentPath(path));
                        })
                    .toList();
              }));
    }
    if ("mt5-quotes".equals(intake)
        && source != NativeQuotes.SOURCE && source != NativeQuotes.REFERENCE)
      return new Catalog("native", List.of());
    if ("mt5-quotes".equals(intake))
      return new Catalog(
          "native",
          jdbc.query(
              "SELECT s.symbol FROM native_feed_symbol s JOIN native_quote_feed f ON"
                  + " f.generation=s.generation WHERE f.id=s.feed_id AND f.id=? AND"
                  + " s.state='SUBSCRIBED' ORDER BY s.symbol",
              (rs, i) -> new Product(rs.getString(1), null, null, null, null, null),
              source == NativeQuotes.SOURCE ? 1 : 2));
    if ("mt5-manager".equals(intake))
      return new Catalog(
          "manager-api",
          jdbc.query(
              """
SELECT symbol,payload->>'$.symbolPath',JSON_VALUE(payload,'$.digits' RETURNING UNSIGNED),
JSON_VALUE(payload,'$.unitsPerLot' RETURNING DECIMAL(28,8)),payload->>'$.profitCurrency'
FROM source_snapshot WHERE source_id=? AND kind='symbol' ORDER BY symbol
""",
              (rs, i) ->
                  new Product(
                      rs.getString(1),
                      rs.getString(2),
                      parentPath(rs.getString(2)),
                      rs.getObject(3),
                      rs.getBigDecimal(4),
                      rs.getString(5)),
              source));
    // API sources can publish symbol metadata on their normal trading events. Only observed
    // symbols are listed until the source supplies its own full instrument catalog.
    return new Catalog(
        "observed",
        jdbc.query(
            """
SELECT symbol,payload->>'$.symbolPath',JSON_VALUE(payload,'$.digits' RETURNING UNSIGNED),
  JSON_VALUE(payload,'$.unitsPerLot' RETURNING DECIMAL(28,8)),payload->>'$.profitCurrency'
FROM (SELECT symbol,payload,ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY observed_at DESC,event_id DESC) n
      FROM live_observation WHERE source_id=? AND symbol IS NOT NULL AND symbol<>'') seen
WHERE n=1 ORDER BY symbol
""",
            (rs, i) ->
                new Product(
                    rs.getString(1),
                    rs.getString(2),
                    parentPath(rs.getString(2)),
                    rs.getObject(3),
                    rs.getBigDecimal(4),
                    rs.getString(5)),
            source));
  }

  public static String parentPath(String path) {
    if (path == null) return "";
    path = path.replace('/', '\\');
    int index = path.lastIndexOf('\\');
    return index < 0 ? "" : path.substring(0, index);
  }

  private static Product product(Map<String, Object> row, String path, String category) {
    return new Product(
        (String) row.get("symbol"),
        path,
        category,
        row.get("digits"),
        row.get("contractSize"),
        (String) row.get("currencyProfit"));
  }
}
