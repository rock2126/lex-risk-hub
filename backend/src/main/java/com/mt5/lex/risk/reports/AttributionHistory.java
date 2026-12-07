package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import java.security.Principal;
import java.time.LocalDateTime;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Historical allocations are edited independently of present-day routing rules. */
@RestController
@RequestMapping("/api/routing-rules/attribution/{kind:logs|events}")
@Transactional
public class AttributionHistory {
  private final JdbcTemplate jdbc;
  private final ObjectMapper mapper;
  private final DataMode mode;
  private final AuditLog audit;
  private final AttributionSnapshots snapshots;

  public AttributionHistory(
      JdbcTemplate jdbc,
      ObjectMapper mapper,
      DataMode mode,
      AuditLog audit,
      AttributionSnapshots snapshots) {
    this.jdbc = jdbc;
    this.mapper = mapper;
    this.mode = mode;
    this.audit = audit;
    this.snapshots = snapshots;
  }

  private ObjectNode parse(String json) {
    try {
      return (ObjectNode) mapper.readTree(json);
    } catch (java.io.IOException e) {
      throw new IllegalStateException(e);
    }
  }

  private String records() {
    if (mode.name().equals("LIVE")) {
      mode.requireSource(103);
      return "live_attribution_record";
    }
    return "demo_attribution_record";
  }

  @PostMapping
  public void create(@PathVariable String kind, @RequestBody ObjectNode changes, Principal actor) {
    mode.require("LIVE");
    mode.requireSource(103);
    var row = mapper.createObjectNode();
    validate(kind, changes, row);
    row.put("source", "manual").put("createdBy", actor.getName());
    jdbc.update(
        "INSERT INTO live_attribution_record(kind,definition) VALUES(?,?)", kind, row.toString());
    long id = jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
    row.put("id", id);
    jdbc.update(
        "UPDATE live_attribution_record SET definition=? WHERE record_id=?", row.toString(), id);
    snapshots.capture(kind, null, row, false, actor.getName());
    audit.record(actor.getName(), "attribution." + kind + ".create", id);
  }

  @GetMapping
  public List<ObjectNode> rows(@PathVariable String kind) {

    return jdbc.query(
        "SELECT definition,revision FROM "
            + records()
            + " WHERE kind=? AND deleted=FALSE"
            + " ORDER BY COALESCE(definition->>'$.eventTime',definition->>'$.effectiveFrom')"
            + " DESC,record_id DESC",
        (rs, i) -> parse(rs.getString(1)).put("revision", rs.getLong(2)),
        kind);
  }

  private void require(boolean valid) {
    if (!valid)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid attribution record");
  }

  private void time(JsonNode value) {
    try {
      LocalDateTime.parse(value.asText().replace(' ', 'T'));
    } catch (java.time.DateTimeException e) {
      require(false);
    }
  }

  private ObjectNode record(String kind, long id) {
    var values =
        jdbc.query(
            "SELECT definition FROM "
                + records()
                + " WHERE kind=? AND record_id=? AND"
                + " deleted=FALSE",
            (rs, i) -> parse(rs.getString(1)),
            kind,
            id);
    if (values.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    return values.get(0);
  }

  @PutMapping("/{id}")
  public void update(
      @PathVariable String kind,
      @PathVariable long id,
      @RequestParam long revision,
      @RequestBody ObjectNode changes,
      Principal actor) {

    var previous = record(kind, id);
    var row = previous.deepCopy();
    validate(kind, changes, row);
    commit(kind, id, revision, row, false, actor);
    snapshots.capture(kind, previous, row, false, actor.getName());
  }

  private void validate(String kind, ObjectNode changes, ObjectNode row) {
    var isEvent = kind.equals("events");
    var keys = new HashSet<>(List.of("server", "login", "groupPattern", "symbolPattern", "note"));
    keys.addAll(
        isEvent
            ? List.of(
                "eventTime", "direction", "transferredLots", "fractionAfter", "anchorFloatingUsd")
            : List.of("securityPattern", "fractionA", "effectiveFrom", "effectiveTo"));
    changes
        .fields()
        .forEachRemaining(
            e -> {
              require(
                  keys.contains(e.getKey())
                      && e.getValue().isValueNode()
                      && e.getValue().asText().length() <= 1000);
              row.set(e.getKey(), e.getValue());
            });
    var fraction = row.path(isEvent ? "fractionAfter" : "fractionA");
    require(fraction.isNumber() && fraction.doubleValue() >= 0 && fraction.doubleValue() <= 1);
    if (row.hasNonNull("login"))
      require(row.path("login").canConvertToLong() && row.path("login").asLong() > 0);
    time(row.path(isEvent ? "eventTime" : "effectiveFrom"));
    if (isEvent) {
      require(Set.of("A2B", "B2A").contains(row.path("direction").asText()));
      require(
          row.path("transferredLots").isNumber() && row.path("transferredLots").doubleValue() > 0);
    } else if (row.hasNonNull("effectiveTo")) {
      time(row.get("effectiveTo"));
      require(row.path("effectiveFrom").asText().compareTo(row.path("effectiveTo").asText()) <= 0);
    }
  }

  @DeleteMapping("/{id}")
  public void delete(
      @PathVariable String kind,
      @PathVariable long id,
      @RequestParam long revision,
      Principal actor) {

    var previous = record(kind, id);
    commit(kind, id, revision, null, true, actor);
    snapshots.capture(kind, previous, null, true, actor.getName());
  }

  private void commit(
      String kind, long id, long revision, ObjectNode row, boolean deleted, Principal actor) {
    if (jdbc.update(
            "UPDATE "
                + records()
                + " SET"
                + " definition=COALESCE(?,definition),deleted=?,revision=revision+1 WHERE kind=?"
                + " AND record_id=? AND revision=? AND deleted=FALSE",
            row == null ? null : row.toString(),
            deleted,
            kind,
            id,
            revision)
        != 1) throw new ResponseStatusException(HttpStatus.CONFLICT);
    audit.record(actor.getName(), "attribution." + kind + (deleted ? ".delete" : ".update"), id);
  }
}
