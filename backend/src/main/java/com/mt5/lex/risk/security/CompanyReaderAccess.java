package com.mt5.lex.risk.security;

import com.mt5.lex.risk.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/users/{id}/company-access")
public class CompanyReaderAccess {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final ConsoleUsers users;
  private final AuditLog audit;

  public CompanyReaderAccess(JdbcTemplate jdbc, DataMode mode, ConsoleUsers users, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.users = users;
    this.audit = audit;
  }

  public record Scope(
      @Positive Long companyId,
      @NotNull @Size(max = 200) Set<@NotNull @Positive Long> sourceIds,
      @NotNull @Size(max = 200) Set<@NotNull @Positive Integer> ruleTypes,
      long revision) {}

  @GetMapping
  @Transactional(readOnly = true)
  public Scope get(@PathVariable long id) {
    var rev =
        jdbc.queryForList(
            "SELECT revision FROM console_user WHERE id=? AND role='COMPANY_READER'",
            Long.class,
            id);
    if (rev.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    var companies =
        jdbc.queryForList(
            "SELECT r.company_id FROM company_reader r JOIN console_company c ON c.id=r.company_id"
                + " WHERE r.user_id=? AND c.data_mode=?",
            Long.class,
            id,
            mode.name());
    if (companies.isEmpty()) return new Scope(null, Set.of(), Set.of(), rev.get(0));
    long company = companies.get(0);
    return new Scope(
        company,
        new TreeSet<>(
            jdbc.queryForList(
                "SELECT source_id FROM company_reader_source WHERE user_id=? AND company_id=?",
                Long.class,
                id,
                company)),
        new TreeSet<>(
            jdbc.queryForList(
                "SELECT rule_type FROM company_reader_rule_type WHERE user_id=? AND company_id=?",
                Integer.class,
                id,
                company)),
        rev.get(0));
  }

  @PutMapping
  @Transactional
  public void replace(
      @PathVariable long id,
      @AuthenticationPrincipal ConsoleIdentity actor,
      @Valid @RequestBody Scope scope) {
    users.authorizeManagement(actor);
    if (jdbc.update(
            "UPDATE console_user SET revision=revision+1 WHERE id=? AND revision=? AND"
                + " role='COMPANY_READER'",
            id,
            scope.revision())
        != 1) throw new ResponseStatusException(HttpStatus.CONFLICT, "User access changed");
    jdbc.update(
        "DELETE r FROM company_reader r JOIN console_company c ON c.id=r.company_id WHERE"
            + " r.user_id=? AND c.data_mode=?",
        id,
        mode.name());
    if (scope.companyId() != null) {
      long company = scope.companyId();
      // Serialize assignments for the company before checking its shared source quota.
      var quota =
          jdbc.queryForList(
              "SELECT max_mt5_sources FROM console_company WHERE id=? AND active AND data_mode=?"
                  + " AND JSON_CONTAINS(products, JSON_QUOTE('RG')) FOR UPDATE",
              Long.class,
              company,
              mode.name());
      if (quota.isEmpty()) throw invalid();
      long ownedMt5 = jdbc.queryForObject(
          "SELECT COUNT(*) FROM company_owned_source o JOIN risk_source s ON s.id=o.source_id"
              + " WHERE o.company_id=? AND s.platform='MT5'", Long.class, company);
      jdbc.update("INSERT INTO company_reader(user_id,company_id) VALUES(?,?)", id, company);
      for (long source : new TreeSet<>(scope.sourceIds())) {
        var platforms = jdbc.queryForList(
                "SELECT s.platform FROM risk_source s JOIN console_company c ON c.id=?"
                    + " WHERE s.id=? AND s.active AND s.mode=?"
                    + " AND JSON_CONTAINS(c.platforms,JSON_QUOTE(s.platform)) FOR UPDATE",
                String.class,
                company,
                source,
                mode.name());
        if (platforms.isEmpty()) throw invalid();
        var owner =
            jdbc.queryForList(
                "SELECT company_id FROM company_owned_source WHERE source_id=? FOR UPDATE",
                Long.class,
                source);
        if (owner.isEmpty()) {
          if ("MT5".equals(platforms.get(0)) && ++ownedMt5 > quota.get(0))
            throw new ResponseStatusException(
                HttpStatus.CONFLICT, "Company MT5 source quota exceeded");
          jdbc.update(
              "INSERT INTO company_owned_source(source_id,company_id) VALUES(?,?)",
              source,
              company);
        } else if (owner.get(0) != company)
          throw new ResponseStatusException(
              HttpStatus.CONFLICT, "Source belongs to another company");
        jdbc.update(
            "INSERT INTO company_reader_source(user_id,company_id,source_id) VALUES(?,?,?)",
            id,
            company,
            source);
      }
      for (int type : scope.ruleTypes()) {
        if (jdbc.update(
                "INSERT INTO company_reader_rule_type(user_id,company_id,rule_type) SELECT"
                    + " ?,?,rule_type FROM rule_schema WHERE rule_type=?",
                id,
                company,
                type)
            != 1) throw invalid();
      }
    } else if (!scope.sourceIds().isEmpty() || !scope.ruleTypes().isEmpty()) throw invalid();
    audit.record(actor.getUsername(), "user.company-access", id);
  }

  private ResponseStatusException invalid() {
    return new ResponseStatusException(
        HttpStatus.BAD_REQUEST, "Invalid company, source or rule type");
  }
}
