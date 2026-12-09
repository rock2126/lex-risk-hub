package com.mt5.lex.risk.admin;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

class Mt5SnapshotSourceRegistryTest {
  @Test
  void acceptsMySqlJdbcUrlWithoutEmbeddedCredentials() {
    String url =
        "jdbc:mysql://db.example.test:3306/mt5?connectionTimeZone=UTC&rewriteBatchedStatements=true";

    assertEquals(url, Mt5SnapshotSourceRegistry.validateJdbcUrl(" " + url + " "));
  }

  @Test
  void rejectsUnsupportedOrCredentialBearingJdbcUrls() {
    assertThrows(
        ResponseStatusException.class,
        () -> Mt5SnapshotSourceRegistry.validateJdbcUrl("jdbc:postgresql://db.example.test/mt5"));
    assertThrows(
        ResponseStatusException.class,
        () ->
            Mt5SnapshotSourceRegistry.validateJdbcUrl(
                "jdbc:mysql://db.example.test/mt5?password=plaintext"));
    assertThrows(
        ResponseStatusException.class,
        () ->
            Mt5SnapshotSourceRegistry.validateJdbcUrl(
                "jdbc:mysql://user:plaintext@db.example.test/mt5"));
  }
}
