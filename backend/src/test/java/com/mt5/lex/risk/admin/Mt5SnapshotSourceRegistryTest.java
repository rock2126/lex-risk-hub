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
    for (String address : new String[]{"jdbc:mysql://[::1]:3306/db", "jdbc:mysql://risk_db/test-1"})
      assertEquals(address, Mt5SnapshotSourceRegistry.validateJdbcUrl(address));
  }

  @Test
  void rejectsUnsupportedOrCredentialBearingJdbcUrls() {
    for (String suffix : new String[] {"/", "/a/extra", ":65536/db", "/db#fragment",
        "/db?sslMode=DISABLED", "/db?useLocalTransactionState=true", "/db?%75ser=a",
        "/db?password1=x", "/db?allowMultiQueries=true", "/db?password=x"})
      assertThrows(ResponseStatusException.class,
          () -> Mt5SnapshotSourceRegistry.validateJdbcUrl("jdbc:mysql://db" + suffix));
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
