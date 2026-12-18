package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import com.mt5.lex.risk.security.CompanyVisibility;
import com.mt5.lex.risk.source.NativeQuoteConfiguration;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.security.Principal;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/sources/mt5-quotes")
@Transactional
public class NativeQuoteSourceRegistry {
  public record Update(
      @NotBlank @Size(max = 120) String name,
      boolean active,
      long revision,
      @NotBlank @Size(max = 255) String host,
      @NotNull @Min(1) @Max(65535) Integer port,
      @NotBlank @Pattern(regexp = "[1-9][0-9]{0,18}") String login,
      @Size(max = 2000) String password,
      @NotBlank @Size(max = 120) String server,
      @NotBlank @Size(max = 5000) String symbols) {}

  private record SourceRow(String name, boolean active, long revision) {}

  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;
  private final NativeQuoteConfiguration configurations;

  public NativeQuoteSourceRegistry(
      JdbcTemplate jdbc,
      DataMode mode,
      AuditLog audit,
      NativeQuoteConfiguration configurations) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
    this.configurations = configurations;
  }

  @GetMapping("/{source}")
  public NativeQuoteConfiguration.View get(@PathVariable long source) {
    mode.require("LIVE");
    int feedId = feedId(source);
    requireSource(source);
    return configurations
        .find(feedId, source)
        .map(configurations::view)
        .orElse(new NativeQuoteConfiguration.View("", 443, "", "", "", false));
  }

  @PutMapping("/{source}")
  public void update(
      @PathVariable long source, @Valid @RequestBody Update update, Principal actor) {
    mode.require("LIVE");
    int feedId = feedId(source);
    SourceRow current = requireSource(source);
    if (current.revision() != update.revision())
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Quote source has changed");
    String name = update.name().strip();
    String password = update.password();
    var existing = configurations.find(feedId, source).orElse(null);
    if (existing != null && !existing.server().isBlank()
        && !existing.server().equals(update.server().strip()))
      throw new ResponseStatusException(HttpStatus.CONFLICT,
          "Use a new quote source ID when changing the broker server");
    if (password == null || password.isBlank()) {
      if (existing == null || existing.password().isBlank()
          || !existing.host().equalsIgnoreCase(update.host().strip())
          || existing.port() != update.port() || !existing.login().equals(update.login()))
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
            "Enter the MT5 password when changing the connection");
      password = existing.password();
    }
    try {
      Long.parseLong(update.login());
    } catch (NumberFormatException invalid) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid MT5 login");
    }

    jdbc.queryForObject(
        "SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
    checkName(name, source);
    RuleController.checkRevision(
        jdbc.update(
            """
            UPDATE risk_source SET name=?,active=?,revision=revision+1
            WHERE id=? AND mode='LIVE' AND intake='mt5-quotes' AND revision=?
            """,
            name,
            update.active(),
            source,
            update.revision()));
    configurations.save(
        feedId,
        source,
        new NativeQuoteConfiguration.Values(
            update.host().strip(),
            update.port(),
            update.login().strip(),
            password,
            update.server().strip(),
            update.symbols().strip()));
    // Invalidate an in-flight batch and its comparison generation before the change is visible.
    jdbc.update("UPDATE native_quote_feed SET owner='',state='DISCONNECTED' WHERE id=?", feedId);
    audit.record(actor.getName(), "source.update", source, "更新 MT5 行情连接配置");
  }

  private SourceRow requireSource(long source) {
    List<SourceRow> rows =
        jdbc.query(
            """
            SELECT name,active,revision FROM risk_source
            WHERE id=? AND mode='LIVE' AND intake='mt5-quotes'
            """
                + CompanyVisibility.current().source("id"),
            (rs, row) ->
                new SourceRow(rs.getString("name"), rs.getBoolean("active"), rs.getLong("revision")),
            source);
    if (rows.isEmpty())
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Quote source not found");
    return rows.get(0);
  }

  private int feedId(long source) {
    try {
      return configurations.feedIdForSource(source);
    } catch (IllegalArgumentException invalid) {
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Quote source not found");
    }
  }

  private void checkName(String name, long except) {
    Integer count =
        jdbc.queryForObject(
            "SELECT COUNT(*) FROM risk_source WHERE name=? AND mode='LIVE' AND id<>?",
            Integer.class,
            name,
            except);
    if (count != null && count > 0)
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Source name already exists");
  }
}
