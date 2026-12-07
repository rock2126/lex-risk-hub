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
      var allowed =
          jdbc.queryForList(
              "SELECT id FROM console_company WHERE id=? AND active AND data_mode=? FOR SHARE",
              Long.class,
              company,
              mode.name());
      if (allowed.isEmpty()) throw invalid();
      jdbc.update("INSERT INTO company_reader(user_id,company_id) VALUES(?,?)", id, company);
      for (long source : new TreeSet<>(scope.sourceIds())) {
        if (jdbc.queryForList(
                "SELECT id FROM risk_source WHERE id=? AND active AND mode=? FOR UPDATE",
                Long.class,
                source,
                mode.name())
            .isEmpty()) throw invalid();
        var owner =
            jdbc.queryForList(
                "SELECT company_id FROM company_owned_source WHERE source_id=?",
                Long.class,
                source);
        if (owner.isEmpty())
          jdbc.update(
              "INSERT INTO company_owned_source(source_id,company_id) VALUES(?,?)",
              source,
              company);
        else if (owner.get(0) != company)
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
