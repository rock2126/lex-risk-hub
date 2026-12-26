package com.mt5.lex.risk.reports;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import java.time.Duration;
import java.util.Map;
import java.util.function.Supplier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.context.SecurityContextHolder;

/** Only for authorized reads of the frozen prototype position rows. Never cache live source data. */
final class DemoTradeCache<T> {
  private record Key(String user, String generation, String query, Map<String, ?> params) {}

  private final Cache<Key, T> entries =
      Caffeine.newBuilder().maximumSize(64).expireAfterAccess(Duration.ofMinutes(3)).build();

  private final JdbcTemplate db;

  DemoTradeCache(JdbcTemplate db) {
    this.db = db;
  }

  T get(String query, Map<String, ?> params, Supplier<T> read) {
    var auth = SecurityContextHolder.getContext().getAuthentication();
    if (auth == null || !auth.isAuthenticated()) return read.get();
    // DemoImporter commits the immutable position rows and their digest together. Resolve it
    // inside the caller's read transaction, including on hits and after a database replacement.
    var versions = db.queryForList(
        "SELECT sha256 FROM demo_import WHERE dataset='prototype'", String.class);
    if (versions.isEmpty() || versions.get(0).isBlank()) return read.get();
    var key = new Key(auth.getName(), versions.get(0), query, Map.copyOf(params));
    return entries.get(key, ignored -> read.get());
  }
}
