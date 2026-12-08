package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.security.Principal;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/sources")
@Transactional
public class SourceRegistry {
  public record Registration(@NotBlank @Size(max = 120) String name, @NotBlank String platform) {}

  public record Update(@NotBlank @Size(max = 120) String name, boolean active, long revision) {}

  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;

  public SourceRegistry(JdbcTemplate jdbc, DataMode mode, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
  }

  @PostMapping
  public Map<String, Long> add(@Valid @RequestBody Registration entry, Principal actor) {
    jdbc.queryForObject(
        "SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
    String name = entry.name.strip();
    checkName(name, 0L);
    long id =
        jdbc.queryForObject(
            "SELECT GREATEST(COALESCE(MAX(id),0),1000)+1 FROM risk_source", Long.class);
    jdbc.update(
        "INSERT INTO risk_source(id,name,platform,mode,intake) VALUES(?,?,?,?,'api')",
        id,
        name,
        PlatformCode.normalize(entry.platform),
        mode.name());
    audit.record(actor.getName(), "source.register", id);
    return Map.of("id", id);
  }

  @PutMapping("/{id}")
  public void edit(@PathVariable long id, @Valid @RequestBody Update update, Principal actor) {
    jdbc.queryForObject(
        "SELECT id FROM source_registry_guard WHERE id=1 FOR UPDATE", Integer.class);
    mode.requireSource(id);
    if (!java.util.Set.of("api", "mt5-manager")
        .contains(jdbc.queryForObject("SELECT intake FROM risk_source WHERE id=?", String.class, id)))
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Deployment manages this source");
    String name = update.name.strip();
    checkName(name, id);
    RuleController.checkRevision(
        jdbc.update(
            "UPDATE risk_source SET name=?,active=?,revision=revision+1 WHERE id=? AND mode=? AND"
                + " revision=?",
            name,
            update.active,
            id,
            mode.name(),
            update.revision));
    audit.record(actor.getName(), "source.update", id);
  }

  private void checkName(String name, long except) {
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM risk_source WHERE name=? AND mode=? AND id<>?",
            Integer.class,
            name,
            mode.name(),
            except)
        > 0) throw new ResponseStatusException(HttpStatus.CONFLICT, "Source name already exists");
  }
}
