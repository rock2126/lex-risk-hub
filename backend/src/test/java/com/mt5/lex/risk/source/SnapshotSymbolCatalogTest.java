package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.jdbc.core.JdbcTemplate;

class SnapshotSymbolCatalogTest {
  @Test
  void refreshesThePersistentCacheFromTheSnapshotCatalog() {
    var snapshot = mock(Mt5SnapshotDatabase.class);
    var jdbc = mock(JdbcTemplate.class);
    doReturn(List.of("EURUSD", "USDJPY")).when(snapshot).read(any());
    when(jdbc.update(anyString(), eq(1), anyString())).thenReturn(1);

    var catalog = new SnapshotSymbolCatalog(snapshot, jdbc, new ObjectMapper());

    assertEquals(List.of("EURUSD", "USDJPY"), catalog.load(1));
    verify(jdbc)
        .update(
            contains("native_quote_symbol_cache"),
            eq(1),
            eq("[\"EURUSD\",\"USDJPY\"]"));
  }

  @Test
  void usesTheOneDayCacheWhenTheSnapshotDatabaseFails() {
    var snapshot = mock(Mt5SnapshotDatabase.class);
    var jdbc = mock(JdbcTemplate.class);
    doThrow(new DataAccessResourceFailureException("snapshot unavailable"))
        .when(snapshot)
        .read(any());
    when(jdbc.queryForList(contains("native_quote_symbol_cache"), eq(String.class), eq(2)))
        .thenReturn(List.of("[\"USDJPY\",\"EURUSD\"]"));

    var catalog = new SnapshotSymbolCatalog(snapshot, jdbc, new ObjectMapper());

    assertEquals(List.of("EURUSD", "USDJPY"), catalog.load(2));
    verify(jdbc, never()).queryForObject(anyString(), eq(Long.class), eq(2));
  }

  @Test
  void doesNotUseAnExpiredCacheWhenTheSnapshotDatabaseFails() {
    var snapshot = mock(Mt5SnapshotDatabase.class);
    var jdbc = mock(JdbcTemplate.class);
    var failure = new DataAccessResourceFailureException("snapshot unavailable");
    doThrow(failure).when(snapshot).read(any());
    when(jdbc.queryForList(contains("native_quote_symbol_cache"), eq(String.class), eq(1)))
        .thenReturn(List.of());
    when(jdbc.queryForObject(contains("native_quote_symbol_cache"), eq(Long.class), eq(1)))
        .thenReturn(1L);

    var catalog = new SnapshotSymbolCatalog(snapshot, jdbc, new ObjectMapper());

    assertSame(failure, assertThrows(RuntimeException.class, () -> catalog.load(1)));
    verify(jdbc, never())
        .queryForList(contains("native_feed_symbol"), eq(String.class), eq(1));
  }

  @Test
  void seedsTheCacheFromPreviouslyPersistedSubscriptionsOnce() {
    var snapshot = mock(Mt5SnapshotDatabase.class);
    var jdbc = mock(JdbcTemplate.class);
    doThrow(new DataAccessResourceFailureException("snapshot unavailable"))
        .when(snapshot)
        .read(any());
    when(jdbc.queryForList(contains("native_quote_symbol_cache"), eq(String.class), eq(2)))
        .thenReturn(List.of());
    when(jdbc.queryForObject(contains("native_quote_symbol_cache"), eq(Long.class), eq(2)))
        .thenReturn(0L);
    when(jdbc.queryForList(contains("native_feed_symbol"), eq(String.class), eq(2)))
        .thenReturn(List.of("USDJPY", "EURUSD", "USDJPY"));
    when(jdbc.update(anyString(), eq(2), anyString())).thenReturn(1);

    var catalog = new SnapshotSymbolCatalog(snapshot, jdbc, new ObjectMapper());

    assertEquals(List.of("EURUSD", "USDJPY"), catalog.load(2));
    verify(jdbc)
        .update(
            contains("native_quote_symbol_cache"),
            eq(2),
            eq("[\"EURUSD\",\"USDJPY\"]"));
  }
}
