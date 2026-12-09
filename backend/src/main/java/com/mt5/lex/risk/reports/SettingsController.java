package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.*;
import com.mt5.lex.risk.rules.RuleController;
import java.security.Principal;
import java.sql.Statement;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/settings/{kind}")
public class SettingsController {
  private final com.mt5.lex.risk.DataMode mode;
  private final JdbcTemplate jdbc;
  private final JsonValues json;
  private final AuditLog audit;
  private final SymbolCategories categories;

  public SettingsController(
      com.mt5.lex.risk.DataMode mode,
      JdbcTemplate jdbc,
      JsonValues json,
      AuditLog audit,
      SymbolCategories categories) {
    this.mode = mode;
    this.jdbc = jdbc;
    this.json = json;
    this.audit = audit;
    this.categories = categories;
  }

  @GetMapping
  public List<?> list(@PathVariable String kind) {
    if ("category".equals(kind)) return categories.forMode(mode.name()).mappings();
    return jdbc.query(
        "SELECT id,revision,config FROM risk_setting WHERE kind=? AND data_mode=? ORDER BY id",
        (rs, i) -> {
          var item = (ObjectNode) json.parse(rs.getString(3));
          return item.put("id", rs.getLong(1)).put("revision", rs.getLong(2));
        },
        kind,
        mode.name());
  }

  @GetMapping("/options")
  public List<String> categoryOptions(@PathVariable String kind) {
    if (!kind.equals("category")) throw invalid();
    return categories.options(mode.name());
  }

  public record CategoryMatch(
      String symbol,
      String category,
      Long mappingId,
      String pattern,
      Integer priority,
      int considered) {}

  @GetMapping("/resolve")
  public CategoryMatch resolve(@PathVariable String kind, @RequestParam String symbol) {
    if (!kind.equals("category") || symbol.isBlank() || symbol.length() > 128) throw invalid();
    String name = symbol.strip();
    var rules = categories.forMode(mode.name());
    int count = rules.mappings().size();
    return rules
        .match(name)
        .map(
            row ->
                new CategoryMatch(
                    name, row.category(), row.id(), row.pattern(), row.priority(), count))
        .orElse(new CategoryMatch(name, rules.directoryCategory(name), null, null, null, count));
  }

  @PostMapping
  @Transactional
  public void create(@PathVariable String kind, @RequestBody ObjectNode input, Principal actor) {
    validate(kind, input);
    var keys = new GeneratedKeyHolder();
    jdbc.update(
        con -> {
          var ps =
              con.prepareStatement(
                  "INSERT INTO risk_setting(kind,config,data_mode,changed_at)"
                      + " VALUES(?,?,?,UTC_TIMESTAMP(6))",
                  Statement.RETURN_GENERATED_KEYS);
          ps.setString(1, kind);
          ps.setString(2, input.toString());
          ps.setString(3, mode.name());
          return ps;
        },
        keys);
    audit.record(
        actor.getName(),
        kind + ".create",
        Objects.requireNonNull(keys.getKey()).longValue(),
        input.toString());
  }

  @PutMapping("/{id}")
  @Transactional
  public void update(
      @PathVariable String kind,
      @PathVariable long id,
      @RequestParam long revision,
      @RequestBody ObjectNode input,
      Principal actor) {
    validate(kind, input);
    RuleController.checkRevision(
        jdbc.update(
            "UPDATE risk_setting SET config=?,revision=revision+1,changed_at=UTC_TIMESTAMP(6) WHERE"
                + " id=? AND kind=? AND revision=? AND data_mode=?",
            input.toString(),
            id,
            kind,
            revision,
            mode.name()));
    audit.record(actor.getName(), kind + ".update", id, input.toString());
  }

  @DeleteMapping("/{id}")
  @Transactional
  public void remove(
      @PathVariable String kind,
      @PathVariable long id,
      @RequestParam long revision,
      Principal actor) {
    RuleController.checkRevision(
        jdbc.update(
            "DELETE FROM risk_setting WHERE id=? AND kind=? AND revision=? AND data_mode=?",
            id,
            kind,
            revision,
            mode.name()));
    audit.record(actor.getName(), kind + ".delete", id, "删除配置 #" + id);
  }

  private void validate(String kind, ObjectNode config) {
    if ("category".equals(kind)) {
      config.retain("category", "pattern", "priority");
      if (config.path("category").isTextual()
          && text(config, "pattern")
          && config.path("priority").isIntegralNumber()
          && config.path("priority").canConvertToInt()) {
        int priority = config.get("priority").intValue();
        if (priority < 0 || priority > 100000) throw invalid();
        String category =
            categories.canonical(mode.name(), config.get("category").asText().strip());
        if (category == null)
          throw new ResponseStatusException(
              HttpStatus.BAD_REQUEST, "Choose a category from the product directory");
        config.put("catalogSelection", true);
        config.put("category", category);
        config.put("pattern", config.get("pattern").asText().strip());
        return;
      }
    } else if ("profile".equals(kind)) {
      config.retain("name", "groups");
      var groups = config.path("groups");
      if (text(config, "name") && groups.isArray() && groups.size() <= 2000) {
        for (JsonNode group : groups)
          if (!group.isTextual() || group.asText().length() > 128) throw invalid();
        return;
      }
    }
    throw invalid();
  }

  private static boolean text(JsonNode row, String key) {
    return row.path(key).isTextual()
        && !row.get(key).asText().isBlank()
        && row.get(key).asText().length() <= 64;
  }

  private static ResponseStatusException invalid() {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid setting");
  }
}
