package com.mt5.lex.risk.source;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
class SnapshotSymbolCatalog {
  private static final Logger LOG = LoggerFactory.getLogger(SnapshotSymbolCatalog.class);
  private static final TypeReference<List<String>> SYMBOLS_TYPE = new TypeReference<>() {};

  private static final String FRESH_CACHE_SQL =
      """
      SELECT symbols FROM native_quote_symbol_cache
      WHERE feed_id=? AND cached_at>=UTC_TIMESTAMP(3)-INTERVAL 1 DAY
      """;
  private static final String CACHE_COUNT_SQL =
      "SELECT COUNT(*) FROM native_quote_symbol_cache WHERE feed_id=?";
  private static final String LEGACY_SYMBOLS_SQL =
      """
      SELECT s.symbol FROM native_feed_symbol s
      JOIN native_quote_feed f ON f.id=s.feed_id AND f.generation=s.generation
      WHERE s.feed_id=? AND s.state='SUBSCRIBED' ORDER BY s.symbol
      """;
  private static final String UPSERT_CACHE_SQL =
      """
      INSERT INTO native_quote_symbol_cache(feed_id,symbols,cached_at)
      VALUES(?,?,UTC_TIMESTAMP(3))
      ON DUPLICATE KEY UPDATE symbols=VALUES(symbols),cached_at=VALUES(cached_at)
      """;

  private final Mt5SnapshotDatabase snapshot;
  private final JdbcTemplate jdbc;
  private final ObjectMapper mapper;

  SnapshotSymbolCatalog(Mt5SnapshotDatabase snapshot, JdbcTemplate jdbc, ObjectMapper mapper) {
    this.snapshot = snapshot;
    this.jdbc = jdbc;
    this.mapper = mapper;
  }

  List<String> load(int feedId) {
    List<String> symbols;
    try {
      symbols =
          snapshot.read(
              conn ->
                  TradingDatabase.rows(conn, "SELECT Symbol FROM mt5_symbols").stream()
                      .map(row -> Objects.toString(row.get("Symbol"), "").strip())
                      .filter(symbol -> !symbol.isEmpty())
                      .distinct()
                      .sorted()
                      .toList());
    } catch (RuntimeException failure) {
      var fallback = fallback(feedId);
      if (fallback.isEmpty()) throw failure;
      var cached = fallback.get();
      LOG.warn(
          "MT5 snapshot unavailable; using {} symbols for quote feed {}",
          cached.legacy() ? "persisted subscriptions" : "one-day cache",
          cached.symbols().size());
      return cached.symbols();
    }

    cache(feedId, symbols);
    return symbols;
  }

  private Optional<Fallback> fallback(int feedId) {
    var fresh = jdbc.queryForList(FRESH_CACHE_SQL, String.class, feedId);
    if (!fresh.isEmpty()) return Optional.of(new Fallback(decode(fresh.get(0)), false));

    Long existing = jdbc.queryForObject(CACHE_COUNT_SQL, Long.class, feedId);
    if (existing != null && existing > 0) return Optional.empty();

    var persisted = jdbc.queryForList(LEGACY_SYMBOLS_SQL, String.class, feedId);
    if (persisted.isEmpty()) return Optional.empty();
    var symbols = persisted.stream().distinct().sorted().toList();
    cache(feedId, symbols);
    return Optional.of(new Fallback(symbols, true));
  }

  private void cache(int feedId, List<String> symbols) {
    try {
      jdbc.update(UPSERT_CACHE_SQL, feedId, mapper.writeValueAsString(symbols));
    } catch (JsonProcessingException failure) {
      throw new IllegalStateException("Could not encode MT5 symbol cache", failure);
    }
  }

  private List<String> decode(String symbolsJson) {
    try {
      var symbols = mapper.readValue(symbolsJson, SYMBOLS_TYPE);
      if (symbols == null) throw new IllegalStateException("MT5 symbol cache is empty");
      return symbols.stream()
          .filter(Objects::nonNull)
          .map(String::strip)
          .filter(symbol -> !symbol.isEmpty())
          .distinct()
          .sorted()
          .toList();
    } catch (JsonProcessingException failure) {
      throw new IllegalStateException("MT5 symbol cache is invalid", failure);
    }
  }

  private record Fallback(List<String> symbols, boolean legacy) {}
}
