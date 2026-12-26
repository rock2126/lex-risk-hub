package com.mt5.lex.risk.reports;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;

class DemoTradeCacheTest {
  @AfterEach
  void clear() {
    SecurityContextHolder.clearContext();
  }

  private void signIn(String user) {
    SecurityContextHolder.getContext().setAuthentication(
        UsernamePasswordAuthenticationToken.authenticated(user, null, List.of()));
  }

  @Test
  void isolatesUsersFiltersAndCommittedImportsAndDoesNotRetainFailures() {
    var db = mock(JdbcTemplate.class);
    var cache = new DemoTradeCache<Integer>(db);
    var calls = new AtomicInteger();
    var a = Map.of("dataset", "hub-open");
    var b = Map.of("dataset", "hub-report");
    String digest = "SELECT sha256 FROM demo_import WHERE dataset='prototype'";
    when(db.queryForList(digest, String.class)).thenReturn(List.of("one"));
    signIn("alice");
    assertEquals(1, cache.get("symbol", a, calls::incrementAndGet));
    assertEquals(1, cache.get("symbol", a, calls::incrementAndGet));
    assertEquals(2, cache.get("symbol", b, calls::incrementAndGet));
    assertEquals(3, cache.get("day", a, calls::incrementAndGet));
    signIn("bob");
    assertEquals(4, cache.get("symbol", a, calls::incrementAndGet));
    when(db.queryForList(digest, String.class)).thenReturn(List.of("two"));
    assertThrows(IllegalStateException.class,
        () -> cache.get("symbol", a, () -> { throw new IllegalStateException(); }));
    assertEquals(5, cache.get("symbol", a, calls::incrementAndGet));
    when(db.queryForList(digest, String.class)).thenReturn(List.of());
    assertEquals(6, cache.get("symbol", a, calls::incrementAndGet));
    assertEquals(7, cache.get("symbol", a, calls::incrementAndGet));
  }
}
