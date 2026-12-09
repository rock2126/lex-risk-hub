package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.admin.SecretCipher;
import org.junit.jupiter.api.Test;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.mock.env.MockEnvironment;

class NativeQuoteConfigurationTest {
  @Test
  void readsEnvironmentFallbackAndNeverIncludesThePasswordInItsView() throws Exception {
    JdbcTemplate jdbc =
        new JdbcTemplate() {
          @Override
          public <T> T queryForObject(String sql, RowMapper<T> mapper, Object... args) {
            throw new EmptyResultDataAccessException(1);
          }
        };
    var environment =
        new MockEnvironment()
            .withProperty("LEX_MT5_QUOTE_HOST", "quotes.example.test")
            .withProperty("LEX_MT5_QUOTE_PORT", "443")
            .withProperty("LEX_MT5_QUOTE_LOGIN", "123456")
            .withProperty("LEX_MT5_QUOTE_PASSWORD", "quote-secret")
            .withProperty("LEX_MT5_QUOTE_SERVER", "Live-Server")
            .withProperty("LEX_MT5_QUOTE_SYMBOLS", "EURUSD,XAUUSD");
    var secrets = new SecretCipher(java.util.Base64.getEncoder().encodeToString(new byte[32]));
    var configurations = new NativeQuoteConfiguration(jdbc, environment, secrets);

    var values = configurations.find(1, 106).orElseThrow();
    assertTrue(values.ready());
    assertEquals("quotes.example.test", values.host());
    assertEquals(123456L, Long.parseLong(values.login()));
    assertTrue(configurations.view(values).hasPassword());
    String json = new ObjectMapper().writeValueAsString(configurations.view(values));
    assertFalse(json.contains("quote-secret"));
    assertFalse(json.contains("\"password\""));
  }

  @Test
  void encryptsLoginAndPasswordBeforePersisting() {
    class CapturingJdbcTemplate extends JdbcTemplate {
      Object[] arguments;

      @Override
      public int update(String sql, Object... args) {
        arguments = args;
        return 1;
      }
    }

    var jdbc = new CapturingJdbcTemplate();
    var secrets = new SecretCipher(java.util.Base64.getEncoder().encodeToString(new byte[32]));
    var configurations =
        new NativeQuoteConfiguration(jdbc, new MockEnvironment(), secrets);
    configurations.save(
        1,
        106,
        new NativeQuoteConfiguration.Values(
            "quotes.example.test", 443, "123456", "quote-secret", "Live-Server", "EURUSD"));

    assertNotEquals("123456", jdbc.arguments[4]);
    assertNotEquals("quote-secret", jdbc.arguments[5]);
    assertEquals(
        "123456",
        secrets.decrypt((String) jdbc.arguments[4], "native-quote/1/106/login"));
    assertEquals(
        "quote-secret",
        secrets.decrypt((String) jdbc.arguments[5], "native-quote/1/106/password"));
  }
}
