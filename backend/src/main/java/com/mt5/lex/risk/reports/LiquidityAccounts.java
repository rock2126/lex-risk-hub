package com.mt5.lex.risk.reports;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import java.math.BigDecimal;
import java.security.Principal;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/liquidity")
public class LiquidityAccounts {
  public record Change(
      String label,
      BigDecimal beginning,
      BigDecimal netDeposit,
      BigDecimal manualCurrent,
      long revision) {}

  public record Account(
      long id,
      String label,
      BigDecimal beginning,
      BigDecimal netDeposit,
      BigDecimal manualCurrent,
      BigDecimal snapshotEquity,
      BigDecimal marginUtilPct,
      boolean builtin,
      long revision,
      BigDecimal pnl) {}

  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;

  public LiquidityAccounts(JdbcTemplate jdbc, DataMode mode, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
  }

  @GetMapping
  public List<Account> list() {
    return jdbc.query(
        """
SELECT id,label,beginning,net_deposit,manual_current,snapshot_equity,margin_util_pct,builtin,revision,
  COALESCE(snapshot_equity,manual_current)-beginning-net_deposit AS pnl
FROM liquidity_account WHERE data_mode=? AND removed=FALSE ORDER BY id
""",
        (rs, i) ->
            new Account(
                rs.getLong(1),
                rs.getString(2),
                rs.getBigDecimal(3),
                rs.getBigDecimal(4),
                rs.getBigDecimal(5),
                rs.getBigDecimal(6),
                rs.getBigDecimal(7),
                rs.getBoolean(8),
                rs.getLong(9),
                rs.getBigDecimal(10)),
        mode.name());
  }

  @PostMapping
  @Transactional
  public void add(@RequestBody Change input, Principal actor) {
    validate(input);
    jdbc.update(
        """
        INSERT INTO liquidity_account(data_mode,label,beginning,net_deposit,manual_current)
        VALUES(?,?,?,?,?)
        """,
        mode.name(),
        input.label().strip(),
        input.beginning(),
        input.netDeposit(),
        input.manualCurrent());
    audit.record(
        actor.getName(),
        "lp.create",
        jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class),
        "名称="
            + input.label().strip()
            + "，期初="
            + input.beginning()
            + "，净入金="
            + input.netDeposit());
  }

  @PutMapping("/{id}")
  @Transactional
  public void update(@PathVariable long id, @RequestBody Change input, Principal actor) {
    validate(input);
    RuleController.checkRevision(
        jdbc.update(
            """
UPDATE liquidity_account SET label=?,beginning=?,net_deposit=?,manual_current=?,revision=revision+1
WHERE id=? AND data_mode=? AND revision=? AND removed=FALSE
""",
            input.label().strip(),
            input.beginning(),
            input.netDeposit(),
            input.manualCurrent(),
            id,
            mode.name(),
            input.revision()));
    audit.record(
        actor.getName(),
        "lp.update",
        id,
        "名称="
            + input.label().strip()
            + "，期初="
            + input.beginning()
            + "，净入金="
            + input.netDeposit());
  }

  @DeleteMapping("/{id}")
  @Transactional
  public void remove(@PathVariable long id, @RequestParam long revision, Principal actor) {
    RuleController.checkRevision(
        jdbc.update(
            """
            UPDATE liquidity_account SET removed=TRUE, revision=revision+1
            WHERE id=? AND data_mode=? AND revision=? AND removed=FALSE AND builtin=FALSE
            """,
            id,
            mode.name(),
            revision));
    audit.record(actor.getName(), "lp.remove", id, "删除 LP 账户 #" + id);
  }

  private static void validate(Change in) {
    if (in.label() == null
        || in.label().isBlank()
        || in.label().length() > 120
        || in.beginning() == null
        || in.netDeposit() == null)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid LP account");
    for (BigDecimal value :
        new BigDecimal[] {in.beginning(), in.netDeposit(), in.manualCurrent()}) {
      if (value != null && (value.precision() - value.scale() > 16 || value.scale() > 8))
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid LP amount");
    }
  }
}
