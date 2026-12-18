package com.mt5.lex.risk.source;

import com.mt5.lex.risk.admin.SecretCipher;
import java.util.Optional;
import org.springframework.core.env.Environment;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public class NativeQuoteConfiguration {
  public record Values(
      String host, int port, String login, String password, String server, String symbols) {
    public boolean ready() {
      return !host.isBlank()
          && port > 0
          && !login.isBlank()
          && !password.isBlank()
          && !server.isBlank()
          && !symbols.isBlank();
    }
  }

  public record View(
      String host, int port, String login, String server, String symbols, boolean hasPassword) {}

  private final JdbcTemplate jdbc;
  private final Environment env;
  private final SecretCipher secrets;

  public NativeQuoteConfiguration(JdbcTemplate jdbc, Environment env, SecretCipher secrets) {
    this.jdbc = jdbc;
    this.env = env;
    this.secrets = secrets;
  }

  public Optional<Values> find(int feedId, long sourceId) {
    try {
      return Optional.of(
          jdbc.queryForObject(
              """
              SELECT host,port,login_credential,password_credential,server_name,symbols
              FROM native_quote_source WHERE feed_id=? AND source_id=?
              """,
              (rs, row) ->
                  new Values(
                      rs.getString("host"),
                      rs.getInt("port"),
                      secrets.decrypt(
                          rs.getString("login_credential"), purpose(feedId, sourceId, "login")),
                      secrets.decrypt(
                          rs.getString("password_credential"), purpose(feedId, sourceId, "password")),
                      rs.getString("server_name"),
                      rs.getString("symbols")),
              feedId,
              sourceId));
    } catch (EmptyResultDataAccessException missing) {
      String prefix = prefix(feedId);
      String host = env.getProperty(prefix + "HOST", "");
      if (host.isBlank()) return Optional.empty();
      return Optional.of(
          new Values(
              host,
              env.getProperty(prefix + "PORT", Integer.class, 443),
              env.getProperty(prefix + "LOGIN", ""),
              env.getProperty(prefix + "PASSWORD", ""),
              env.getProperty(prefix + "SERVER", ""),
              env.getProperty(prefix + "SYMBOLS", "")));
    }
  }

  public Optional<Values> forSource(long sourceId) {
    int feedId = feedIdForSource(sourceId);
    return find(feedId, sourceId);
  }

  public View view(Values values) {
    return new View(
        values.host(),
        values.port(),
        values.login(),
        values.server(),
        values.symbols(),
        !values.password().isBlank());
  }

  public boolean configured(long sourceId) {
    Values values = forSource(sourceId).orElse(null);
    return values != null && values.ready();
  }

  public boolean referenceConfigured() {
    if (NativeQuotes.SOURCE == NativeQuotes.REFERENCE) return false;
    Values values = find(2, NativeQuotes.REFERENCE).orElse(null);
    return values != null && values.ready();
  }

  /** A configured rule is allowed to wait for ticks, but it must have two distinct brokers. */
  public boolean comparisonAvailable() {
    if (!referenceConfigured() || !configured(NativeQuotes.SOURCE)) return false;
    return Integer.valueOf(2).equals(jdbc.queryForObject(
        "SELECT COUNT(*) FROM risk_source WHERE id IN (?,?) AND mode='LIVE'"
            + " AND intake='mt5-quotes' AND active",
        Integer.class, NativeQuotes.SOURCE, NativeQuotes.REFERENCE));
  }

  public int feedIdForSource(long sourceId) {
    if (sourceId == NativeQuotes.SOURCE) return 1;
    if (sourceId == NativeQuotes.REFERENCE && sourceId != NativeQuotes.SOURCE) return 2;
    throw new IllegalArgumentException("Unsupported native quote source");
  }

  public void save(int feedId, long sourceId, Values values) {
    jdbc.update(
        """
        INSERT INTO native_quote_source
          (feed_id,source_id,host,port,login_credential,password_credential,server_name,symbols)
        VALUES(?,?,?,?,?,?,?,?)
        ON DUPLICATE KEY UPDATE source_id=VALUES(source_id),host=VALUES(host),port=VALUES(port),
          login_credential=VALUES(login_credential),password_credential=VALUES(password_credential),
          server_name=VALUES(server_name),symbols=VALUES(symbols)
        """,
        feedId,
        sourceId,
        values.host(),
        values.port(),
        secrets.encrypt(values.login(), purpose(feedId, sourceId, "login")),
        secrets.encrypt(values.password(), purpose(feedId, sourceId, "password")),
        values.server(),
        values.symbols());
  }

  private static String prefix(int feedId) {
    return switch (feedId) {
      case 1 -> "LEX_MT5_QUOTE_";
      case 2 -> "LEX_MT5_REFERENCE_";
      default -> throw new IllegalArgumentException("Unsupported native quote feed");
    };
  }

  private static String purpose(int feedId, long sourceId, String field) {
    return "native-quote/" + feedId + "/" + sourceId + "/" + field;
  }
}
