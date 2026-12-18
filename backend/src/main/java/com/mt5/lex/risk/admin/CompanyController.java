package com.mt5.lex.risk.admin;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import java.security.Principal;
import java.util.List;
import java.util.Set;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/companies")
public class CompanyController {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final ObjectMapper json;
  private final AuditLog audit;

  public CompanyController(JdbcTemplate jdbc, DataMode mode, ObjectMapper json, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.json = json;
    this.audit = audit;
  }

  public record Company(
      long id,
      String code,
      String name,
      boolean active,
      List<String> products,
      List<String> platforms,
      long maxMt5Sources,
      long revision) {}

  @GetMapping
  public List<Company> list() {
    return jdbc.query(
        "SELECT * FROM console_company WHERE data_mode=? ORDER BY name,id",
        (rs, i) ->
            new Company(
                rs.getLong("id"),
                rs.getString("code"),
                rs.getString("name"),
                rs.getBoolean("active"),
                strings(rs.getString("products")),
                strings(rs.getString("platforms")),
                rs.getLong("max_mt5_sources"),
                rs.getLong("revision")),
        mode.name());
  }

  private List<String> strings(String value) {
    try {
      return json.readValue(value, new TypeReference<List<String>>() {});
    } catch (tools.jackson.core.JacksonException e) {
      throw new IllegalStateException("Invalid stored company options", e);
    }
  }

  @PostMapping
  @Transactional
  public void create(@RequestBody Company company, Principal actor) throws java.io.IOException {
    save(null, company, actor);
  }

  @PutMapping("/{id}")
  @Transactional
  public void update(@PathVariable long id, @RequestBody Company company, Principal actor)
      throws java.io.IOException {
    save(id, company, actor);
  }

  private void save(Long id, Company c, Principal actor) throws java.io.IOException {
    if (c.code() == null
        || !c.code().matches("[A-Za-z0-9_-]{1,50}")
        || c.name() == null
        || c.name().isBlank()
        || c.name().length() > 150
        || c.products() == null
        || c.products().isEmpty()
        || c.products().stream().anyMatch(p -> p == null || !Set.of("HUB", "RG").contains(p))
        || c.platforms() == null
        || c.maxMt5Sources() < 0 || c.maxMt5Sources() > 9_007_199_254_740_991L)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid company");
    String products = json.writeValueAsString(c.products().stream().distinct().toList()),
        platforms =
            json.writeValueAsString(
                c.platforms().stream().map(PlatformCode::normalize).distinct().toList());
    try {
      if (id == null) {
        jdbc.update(
            "INSERT INTO"
                + " console_company(data_mode,code,name,active,products,platforms,max_mt5_sources)"
                + " VALUES(?,?,?,?,?,?,?)",
            mode.name(),
            c.code(),
            c.name().strip(),
            c.active(),
            products,
            platforms,
            c.maxMt5Sources());
        audit.record(
            actor.getName(),
            "company.create",
            jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class));
      } else {
        RuleController.checkRevision(
            jdbc.update(
                "UPDATE console_company SET"
                    + " code=?,name=?,active=?,products=?,platforms=?,max_mt5_sources=?,revision=revision+1"
                    + " WHERE id=? AND data_mode=? AND revision=?",
                c.code(),
                c.name().strip(),
                c.active(),
                products,
                platforms,
                c.maxMt5Sources(),
                id,
                mode.name(),
                c.revision()));
        audit.record(actor.getName(), "company.update", id);
      }
    } catch (DuplicateKeyException e) {
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Company code already exists");
    }
  }
}
