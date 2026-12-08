package com.mt5.lex.risk.engine;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.*;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/sources")
public class EventController {
  private final com.mt5.lex.risk.DataMode mode;
  private final RiskEngine engine;
  private final JdbcTemplate jdbc;

  public EventController(com.mt5.lex.risk.DataMode mode, RiskEngine engine, JdbcTemplate jdbc) {
    this.engine = engine;
    this.mode = mode;
    this.jdbc = jdbc;
  }

  @org.springframework.transaction.annotation.Transactional
  @PostMapping("/{source}/events")
  public RiskEngine.Result events(@PathVariable long source, @RequestBody List<ObjectNode> events) {
    mode.requireSource(source);
    if (source == 103 || source == 105 || source == com.mt5.lex.risk.source.NativeQuotes.SOURCE
        || "mt5-manager".equals(jdbc.queryForObject("SELECT intake FROM risk_source WHERE id=?", String.class, source)))
      throw new ResponseStatusException(
          HttpStatus.METHOD_NOT_ALLOWED, "MT5 events are collected by the managed source");
    try {
      var result = engine.ingest(source, events);
      if (result.accepted() > 0) {
        jdbc.update(
            """
            UPDATE risk_source SET last_success_at=UTC_TIMESTAMP(6),
            source_as_of=(SELECT MAX(observed_at) FROM live_observation WHERE source_id=?)
            WHERE id=? AND intake='api'
            """,
            source,
            source);
      }
      return result;
    } catch (IllegalArgumentException | DateTimeException e) {
      throw new ResponseStatusException(
          HttpStatus.BAD_REQUEST, "Invalid source event or timestamp");
    }
  }

  @Scheduled(fixedDelayString = "${LEX_EVALUATE_MS:${FINCTRA_EVALUATE_MS:5000}}")
  public void tick() {
    // Demo clocks advance only on explicit replay. Wall time would produce false stale-quote
    // alerts.
    var live =
        jdbc.queryForList(
            """
SELECT s.id FROM risk_source s WHERE s.mode='LIVE' AND s.active=TRUE AND s.id <> 103 AND s.intake NOT IN ('mt5-quotes','mt5-manager')
AND EXISTS(SELECT 1 FROM engine_inventory i WHERE i.source_id=s.id)
AND EXISTS(SELECT 1 FROM risk_rule r WHERE r.source_id=s.id AND r.enabled=true)
""",
            Long.class);
    for (long id : live) engine.tick(id, Instant.now());
  }
}
