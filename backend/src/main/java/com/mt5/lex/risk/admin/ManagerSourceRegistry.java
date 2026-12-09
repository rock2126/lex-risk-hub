package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.source.ManagerApiClient;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.security.Principal;
import java.time.ZoneId;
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
    try {
      ZoneId.of(entry.serverZone());
      return client.identity(ManagerApiClient.endpoint(entry.endpoint()), entry.token());
    } catch (IllegalArgumentException | java.time.DateTimeException invalid) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid Manager endpoint or server timezone");
    } catch (RuntimeException unavailable) {
      throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Manager API connection failed");
    }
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
