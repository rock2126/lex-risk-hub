package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import com.mt5.lex.risk.security.CompanyVisibility;
import com.mt5.lex.risk.source.ManagerApiClient;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.security.Principal;
import java.time.DateTimeException;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/sources/manager-api")
public class ManagerSourceRegistry {
  public record Registration(@Size(max = 120) String name,
      @NotBlank @Size(max = 2048) String endpoint, @Size(max = 2000) String token,
      @NotBlank @Size(max = 80) String serverZone) {}

  public record Update(
      @NotBlank @Size(max = 120) String name,
      boolean active,
      long revision,
      @NotBlank @Size(max = 2048) String endpoint,
      @Size(max = 2000) String token,
      boolean clearToken,
      @NotBlank @Size(max = 80) String serverZone) {}

  public record View(
      String endpoint,
      String serverName,
      String serverAddress,
      String serverZone,
      boolean hasToken) {}

  private record Stored(
      String name,
      boolean active,
      long revision,
      String endpoint,
      String credential,
      String serverName,
      String serverAddress,
      String serverZone) {}

  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;
  private final ManagerApiClient client;
  private final SecretCipher secrets;
  private final TransactionTemplate transactions;

  public ManagerSourceRegistry(JdbcTemplate jdbc, DataMode mode, AuditLog audit,
      ManagerApiClient client, SecretCipher secrets, TransactionTemplate transactions) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
    this.client = client;
    this.secrets = secrets;
    this.transactions = transactions;
  }

  @PostMapping("/test")
  public ManagerApiClient.Identity test(@Valid @RequestBody Registration entry) {
    mode.require("LIVE");
    return identity(entry.endpoint(), entry.token(), entry.serverZone());
  }

  @GetMapping("/{source}")
  public View get(@PathVariable long source) {
    mode.require("LIVE");
    Stored current = current(source);
    return new View(
        current.endpoint(),
        current.serverName(),
        current.serverAddress(),
        current.serverZone(),
        current.credential() != null && !current.credential().isBlank());
  }

  @PutMapping("/{source}")
  public void update(@PathVariable long source, @Valid @RequestBody Update update, Principal actor) {
    mode.require("LIVE");
    Stored current = current(source);
    if (current.revision() != update.revision())
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Manager source has changed");
    String name = update.name().strip();
    String endpoint = normalizeEndpoint(update.endpoint(), update.serverZone());
    boolean replacement = update.token() != null && !update.token().isBlank();
    if (replacement && update.clearToken())
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Cannot replace and clear a token");
    if (!replacement && !update.clearToken() && current.credential() != null
        && !endpoint.equals(current.endpoint()))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
          "Enter or clear the token when changing the Manager endpoint");
    String purpose = "manager-source/" + source;
    String token = replacement ? update.token()
        : update.clearToken() ? null : secrets.decrypt(current.credential(), purpose);
    var identity = identity(endpoint, token, update.serverZone());
    if (!current.serverName().equals(identity.serverName()))
      throw new ResponseStatusException(
          HttpStatus.CONFLICT, "Manager endpoint belongs to a different server");
    String credential = replacement ? secrets.encrypt(token, purpose)
        : update.clearToken() ? null : current.credential();
    transactions.execute(
        status -> {
          jdbc.queryForObject(
              "SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
          if (Objects.requireNonNull(
                      jdbc.queryForObject(
                          "SELECT COUNT(*) FROM risk_source WHERE name=? AND mode='LIVE' AND id<>?",
                          Integer.class,
                          name,
                          source))
                  > 0
              || Objects.requireNonNull(
                      jdbc.queryForObject(
                          "SELECT COUNT(*) FROM manager_api_source WHERE endpoint=? AND source_id<>?",
                          Integer.class,
                          endpoint,
                          source))
                  > 0)
            throw new ResponseStatusException(
                HttpStatus.CONFLICT, "Manager data source already exists");

          RuleController.checkRevision(
              jdbc.update(
                  """
                  UPDATE risk_source SET name=?,active=?,revision=revision+1
                  WHERE id=? AND mode='LIVE' AND intake='mt5-manager' AND revision=?
                  """,
                  name,
                  update.active(),
                  source,
                  update.revision()));
          jdbc.update(
              """
              UPDATE manager_api_source
              SET endpoint=?,credential=?,server_name=?,server_address=?,server_zone=?
              WHERE source_id=?
              """,
              endpoint,
              credential,
              identity.serverName(),
              identity.serverAddress(),
              update.serverZone().strip(),
              source);
          audit.record(actor.getName(), "source.update", source, "修改 Manager API 连接配置");
          return null;
        });
  }

  private ManagerApiClient.Identity identity(String endpoint, String token, String serverZone) {
    try {
      ZoneId.of(serverZone);
      return client.identity(ManagerApiClient.endpoint(endpoint), token);
    } catch (IllegalArgumentException | DateTimeException invalid) {
      throw new ResponseStatusException(
          HttpStatus.BAD_REQUEST, "Invalid Manager endpoint or server timezone");
    } catch (RuntimeException unavailable) {
      throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Manager API connection failed");
    }
  }

  private String normalizeEndpoint(String endpoint, String serverZone) {
    try {
      ZoneId.of(serverZone);
      return ManagerApiClient.endpoint(endpoint);
    } catch (IllegalArgumentException | DateTimeException invalid) {
      throw new ResponseStatusException(
          HttpStatus.BAD_REQUEST, "Invalid Manager endpoint or server timezone");
    }
  }

  private Stored current(long source) {
    List<Stored> rows =
        jdbc.query(
            """
            SELECT s.name,s.active,s.revision,m.endpoint,m.credential,m.server_name,
              m.server_address,m.server_zone
            FROM risk_source s JOIN manager_api_source m ON m.source_id=s.id
            WHERE s.id=? AND s.mode='LIVE' AND s.intake='mt5-manager'
            """
                + CompanyVisibility.current().source("s.id"),
            (rs, row) ->
                new Stored(
                    rs.getString("name"),
                    rs.getBoolean("active"),
                    rs.getLong("revision"),
                    rs.getString("endpoint"),
                    rs.getString("credential"),
                    rs.getString("server_name"),
                    rs.getString("server_address"),
                    rs.getString("server_zone")),
            source);
    if (rows.isEmpty())
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Manager source not found");
    return rows.get(0);
  }

  @PostMapping
  public Map<String, Long> add(@Valid @RequestBody Registration entry, Principal actor) {
    var identity = test(entry);
    String endpoint = ManagerApiClient.endpoint(entry.endpoint());
    String name = entry.name() == null || entry.name().isBlank()
        ? "MT5 Manager API · " + identity.serverName() : entry.name().strip();
    if (name.length() > 120) name = identity.serverName();
    String displayName = name;
    return transactions.execute(status -> {
      jdbc.queryForObject("SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
      if (Objects.requireNonNull(jdbc.queryForObject("SELECT COUNT(*) FROM risk_source WHERE name=? AND mode='LIVE'",
              Integer.class, displayName)) > 0
          || Objects.requireNonNull(jdbc.queryForObject("SELECT COUNT(*) FROM manager_api_source WHERE endpoint=?",
              Integer.class, endpoint)) > 0)
        throw new ResponseStatusException(HttpStatus.CONFLICT, "Manager data source already exists");
      long id = Objects.requireNonNull(jdbc.queryForObject("SELECT GREATEST(COALESCE(MAX(id),0),1000)+1 FROM risk_source", Long.class));
      jdbc.update("INSERT INTO risk_source(id,name,platform,mode,intake) VALUES(?,?,'MT5','LIVE','mt5-manager')",
          id, displayName);
      String credential = entry.token() == null || entry.token().isBlank() ? null
          : secrets.encrypt(entry.token(), "manager-source/" + id);
      jdbc.update("""
          INSERT INTO manager_api_source(source_id,endpoint,credential,server_name,server_address,server_zone)
          VALUES(?,?,?,?,?,?)
          """, id, endpoint, credential, identity.serverName(), identity.serverAddress(), entry.serverZone());
      audit.record(
          actor.getName(),
          "source.manager.register",
          id,
          "名称=" + displayName + "，服务器=" + identity.serverName() + "，地址=" + endpoint);
      return Map.of("id", id);
    });
  }
}
