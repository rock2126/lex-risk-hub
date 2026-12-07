package com.mt5.lex.risk.source;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.math.BigDecimal;
import java.security.Principal;
import java.time.Instant;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/**
 * Immutable, broker-specific quote history for execution analysis. Sequence orders ticks at the
 * same microsecond.
 */
@RestController
@RequestMapping("/api/admin/quote-history")
public class QuoteArchive {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final AuditLog audit;

  public QuoteArchive(JdbcTemplate jdbc, DataMode mode, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.audit = audit;
  }

  public record Tick(
      @NotBlank @Size(max = 128) String symbol,
      @NotNull Instant at,
      @NotNull @PositiveOrZero Long sequence,
      @NotNull @DecimalMin(value = "0", inclusive = false) @Digits(integer = 20, fraction = 12)
          BigDecimal bid,
      @NotNull @DecimalMin(value = "0", inclusive = false) @Digits(integer = 20, fraction = 12)
          BigDecimal ask) {}

  public record Batch(@NotEmpty @Size(max = 1000) List<@NotNull @Valid Tick> ticks) {}

  @PostMapping("/{source}")
  @Transactional
  public Map<String, Integer> append(
      @PathVariable long source, @Valid @RequestBody Batch batch, Principal actor) {
    mode.require("LIVE");
    mode.requireSource(source);
    Instant now = Instant.now();
    jdbc.queryForObject(
        "SELECT id FROM risk_source WHERE id=? AND active FOR UPDATE", Long.class, source);
    int inserted = 0;
    for (Tick tick : batch.ticks()) {
      if (tick.ask.compareTo(tick.bid) < 0
          || tick.at.isAfter(now)
          || tick.at.isBefore(Instant.EPOCH)
          || tick.at.getNano() % 1000 != 0)
        throw new ResponseStatusException(
            HttpStatus.BAD_REQUEST, "Invalid quote or timestamp precision");
      long micro = tick.at.getEpochSecond() * 1_000_000 + tick.at.getNano() / 1000;
      var existing =
          jdbc.queryForList(
              "SELECT bid,ask FROM quote_tick WHERE source_id=? AND symbol=? AND time_micro=? AND"
                  + " sequence_no=?",
              source,
              tick.symbol,
              micro,
              tick.sequence);
      if (existing.isEmpty()) {
        jdbc.update(
            "INSERT INTO quote_tick(source_id,symbol,time_micro,sequence_no,bid,ask)"
                + " VALUES(?,?,?,?,?,?)",
            source,
            tick.symbol,
            micro,
            tick.sequence,
            tick.bid,
            tick.ask);
        inserted++;
      } else {
        var row = existing.get(0);
        if (((BigDecimal) row.get("bid")).compareTo(tick.bid) != 0
            || ((BigDecimal) row.get("ask")).compareTo(tick.ask) != 0)
          throw new ResponseStatusException(
              HttpStatus.CONFLICT, "Stored quote has different prices");
      }
    }
    if (inserted > 0) audit.record(actor.getName(), "quote-history.import", source);
    return Map.of("inserted", inserted, "duplicates", batch.ticks.size() - inserted);
  }
}
