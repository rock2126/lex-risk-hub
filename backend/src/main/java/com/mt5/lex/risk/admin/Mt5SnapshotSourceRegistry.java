package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import com.mt5.lex.risk.security.CompanyVisibility;
import com.mt5.lex.risk.source.Mt5SnapshotDatabase;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.security.Principal;
import java.time.DateTimeException;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/sources/mt5-snapshot")
public class Mt5SnapshotSourceRegistry {
  public record View(
      String name,
      boolean active,
      long revision,
      String jdbcUrl,
      String username,
      String sslMode,
      String serverZone,
      boolean hasPassword) {}

  public record Update(
      @NotBlank @Size(max = 120) String name,
      boolean active,
      long revision,
      @NotBlank @Size(max = 2048) String jdbcUrl,
      @NotBlank @Size(max = 255) String username,
      @Size(max = 2000) String password,
      @Size(max = 20) String sslMode,
      @NotBlank @Size(max = 80) String serverZone) {}

  private record SourceRow(String name, boolean active, long revision) {}

  private record Stored(String jdbcUrl, String username, String password, String sslMode, String zone) {}

  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;
  private final SecretCipher secrets;
  private final Mt5SnapshotDatabase database;

  public Mt5SnapshotSourceRegistry(
      JdbcTemplate jdbc,
      DataMode mode,
      AuditLog audit,
      SecretCipher secrets,
      Mt5SnapshotDatabase database) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
    this.secrets = secrets;
    this.database = database;
  }

  @GetMapping("/{source}")
  public View get(@PathVariable long source) {
    mode.require("LIVE");
    SourceRow sourceRow = current(source);
    Stored stored = stored();
    if (stored == null) {
      return new View(
          sourceRow.name(),
          sourceRow.active(),
          sourceRow.revision(),
          database.environment("risk.runtime.mt5-snapshot-jdbc-url"),
          database.environment("risk.runtime.mt5-snapshot-user"),
          database.environment("risk.runtime.mt5-snapshot-ssl-mode"),
          database.environment("risk.runtime.mt5-server-zone"),
          !database.environment("risk.runtime.mt5-snapshot-password").isBlank());
    }
    return new View(
        sourceRow.name(),
        sourceRow.active(),
        sourceRow.revision(),
        stored.jdbcUrl(),
        stored.username(),
        stored.sslMode(),
        stored.zone(),
        !stored.password().isBlank());
  }

  @PutMapping("/{source}")
  @Transactional
  public void update(
      @PathVariable long source, @Valid @RequestBody Update update, Principal actor) {
    mode.require("LIVE");
    if (source != Mt5SnapshotDatabase.SOURCE_ID)
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Snapshot source not found");

    jdbc.queryForObject("SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
    SourceRow current = current(source);
    if (current.revision() != update.revision())
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Snapshot source has changed");
    String name = update.name().strip();
    if (Objects.requireNonNull(
            jdbc.queryForObject(
                "SELECT COUNT(*) FROM risk_source WHERE name=? AND mode='LIVE' AND id<>?",
                Integer.class,
                name,
                source))
        > 0) {
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Source name already exists");
    }

    String url = validateJdbcUrl(update.jdbcUrl());
    String user = update.username().strip();
    String sslMode = update.sslMode() == null ? "" : update.sslMode().strip().toUpperCase();
    if (!List.of("", "DISABLED", "PREFERRED", "REQUIRED", "VERIFY_CA", "VERIFY_IDENTITY")
        .contains(sslMode)) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid MySQL TLS mode");
    }
    String serverZone = update.serverZone().strip();
    try {
      ZoneId.of(serverZone);
    } catch (DateTimeException invalid) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid server timezone");
    }

    Stored existing = stored();
    String password = update.password();
    if (password == null || password.isBlank()) {
      var previous = existing == null ? environmentSettings() : existing;
      if (!url.equals(previous.jdbcUrl()) || !user.equals(previous.username())
          || !sslMode.equalsIgnoreCase(previous.sslMode()))
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
            "Enter the MySQL password when changing the connection");
      password = previous.password();
    }
    if (password.isBlank())
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "MySQL password is required");

    jdbc.update(
        """
        INSERT INTO mt5_snapshot_source
          (source_id,jdbc_url,username,password_credential,ssl_mode,server_zone)
        VALUES(103,?,?,?,?,?)
        ON DUPLICATE KEY UPDATE jdbc_url=VALUES(jdbc_url),username=VALUES(username),
          password_credential=VALUES(password_credential),ssl_mode=VALUES(ssl_mode),
          server_zone=VALUES(server_zone)
        """,
        url,
        user,
        secrets.encrypt(password, Mt5SnapshotDatabase.PASSWORD_PURPOSE),
        sslMode,
        serverZone);
    RuleController.checkRevision(
        jdbc.update(
            """
            UPDATE risk_source SET name=?,active=?,revision=revision+1
            WHERE id=? AND mode='LIVE' AND intake='managed' AND revision=?
            """,
            name,
            update.active(),
            source,
            update.revision()));
    database.reconfigure(url, user, password, sslMode, serverZone, current.revision() + 1);
    audit.record(actor.getName(), "source.update", source, "更新 MT5 快照 MySQL 连接配置");
  }

  private Stored environmentSettings() {
    return new Stored(
        database.environment("risk.runtime.mt5-snapshot-jdbc-url"),
        database.environment("risk.runtime.mt5-snapshot-user"),
        database.environment("risk.runtime.mt5-snapshot-password"),
        database.environment("risk.runtime.mt5-snapshot-ssl-mode"),
        database.environment("risk.runtime.mt5-server-zone"));
  }

  private SourceRow current(long source) {
    if (source != Mt5SnapshotDatabase.SOURCE_ID)
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Snapshot source not found");
    List<SourceRow> rows =
        jdbc.query(
            """
            SELECT name,active,revision FROM risk_source
            WHERE id=? AND mode='LIVE' AND intake='managed'
            """
                + CompanyVisibility.current().source("id"),
            (rs, row) ->
                new SourceRow(rs.getString("name"), rs.getBoolean("active"), rs.getLong("revision")),
            source);
    if (rows.isEmpty())
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Snapshot source not found");
    return rows.get(0);
  }

  private Stored stored() {
    try {
      return jdbc.queryForObject(
          """
          SELECT jdbc_url,username,password_credential,ssl_mode,server_zone
          FROM mt5_snapshot_source WHERE source_id=103
          """,
          (rs, row) ->
              new Stored(
                  rs.getString("jdbc_url"),
                  rs.getString("username"),
                  secrets.decrypt(
                      rs.getString("password_credential"),
                      Mt5SnapshotDatabase.PASSWORD_PURPOSE),
                  rs.getString("ssl_mode"),
                  rs.getString("server_zone")));
    } catch (EmptyResultDataAccessException missing) {
      return null;
    }
  }

  static String validateJdbcUrl(String input) {
    String url = input.strip();
    // Keep credentials, TLS and driver behaviour under server control. A JDBC URL can
    // otherwise override the pool configuration, including transaction handling.
    try {
      if (!url.startsWith("jdbc:mysql://")) throw new IllegalArgumentException();
      var uri = java.net.URI.create(url.substring(5));
      if (uri.getRawAuthority() == null
          || !uri.getRawAuthority().matches("(?:[A-Za-z0-9_.-]+|\\[[0-9A-Fa-f:]+])(?::[0-9]{1,5})?")
          || uri.getRawFragment() != null
          || !uri.getRawPath().matches("/[A-Za-z0-9_$-]{1,64}"))
        throw new IllegalArgumentException();
      var authority = uri.getRawAuthority();
      int colon = authority.lastIndexOf(':');
      if (colon > authority.lastIndexOf(']')) {
        int port = Integer.parseInt(authority.substring(colon + 1));
        if (port < 1 || port > 65535) throw new IllegalArgumentException();
      }
      var options = uri.getRawQuery();
      if (options != null) {
        for (String option : options.split("&", -1)) {
          if (!option.matches("(?i)(connectionTimeZone|serverTimezone|characterEncoding|"
              + "rewriteBatchedStatements|useUnicode|zeroDateTimeBehavior)=[A-Za-z0-9_./+:-]+"))
            throw new IllegalArgumentException();
        }
      }
      return url;
    } catch (IllegalArgumentException invalid) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
          "Invalid MySQL JDBC URL or unsupported connection option");
    }
  }
}
