package com.mt5.lex.risk.engine;

import tools.jackson.databind.node.ObjectNode;
import java.time.*;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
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

  // A second writer can wait on the source lock. Its duplicate and watermark reads must
  // then see the first writer's commit, even though the access check ran before the lock.
  @Transactional(isolation = Isolation.READ_COMMITTED)
  @PostMapping("/{source}/events")
  public RiskEngine.Result events(@PathVariable long source, @RequestBody List<ObjectNode> events) {
    mode.requireSource(source);
    String intake = jdbc.queryForObject("SELECT intake FROM risk_source WHERE id=?", String.class, source);
    if (!"api".equals(intake) && !"DEMO".equals(mode.name()))
      throw new ResponseStatusException(
          HttpStatus.METHOD_NOT_ALLOWED, "MT5 events are collected by the managed source");
    try {
      if (events.size() > 5000)
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Maximum 5000 events per transaction");
      Instant latest = "LIVE".equals(mode.name()) ? Instant.now().plusSeconds(60) : Instant.MAX;
      for (var event : events) MarketEvent.validateExternal(event, latest);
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

  @Scheduled(fixedDelayString = "${LEX_EVALUATE_MS:5000}")
  public void tick() {
    // Demo clocks advance only on explicit replay. Wall time would produce false stale-quote
    // alerts.
    var live =
        jdbc.queryForList(
            """
SELECT s.id FROM risk_source s WHERE s.mode='LIVE' AND s.active=TRUE AND s.intake='api'
AND EXISTS(SELECT 1 FROM engine_inventory i WHERE i.source_id=s.id)
AND EXISTS(SELECT 1 FROM risk_rule r WHERE r.source_id=s.id AND r.enabled=true)
""",
            Long.class);
    for (long id : live) engine.tick(id, Instant.now());
  }
}
