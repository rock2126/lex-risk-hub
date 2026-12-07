package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.DataMode;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/reports/hub-abadmin/local-snapshots")
public class AttributionSnapshots {
  private final ObjectMapper mapper;
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private static final DateTimeFormatter BROKER =
      DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss").withZone(ZoneOffset.ofHours(3));

  public AttributionSnapshots(ObjectMapper mapper, JdbcTemplate jdbc, DataMode mode) {
    this.mapper = mapper;
    this.jdbc = jdbc;
    this.mode = mode;
  }

  private ObjectNode parse(String json) {
    try {
      return (ObjectNode) mapper.readTree(json);
    } catch (java.io.IOException e) {
      throw new IllegalStateException(e);
    }
  }

  @GetMapping
  public List<ObjectNode> rows() {
    mode.require("DEMO");
    return jdbc.query(
        "SELECT id,payload FROM demo_attribution_snapshot ORDER BY id DESC",
        (rs, i) -> parse(rs.getString(2)).put("id", "local-" + rs.getLong(1)));
  }

  void capture(String kind, ObjectNode before, ObjectNode after, boolean deleted, String actor) {
    ObjectNode record = deleted ? before : after;
    if (!record.hasNonNull("login")) return;
    String login = record.path("login").asText(), server = record.path("server").asText("");
    var accounts =
        jdbc.query(
            "SELECT payload FROM report_row WHERE dataset='hub-account' AND section_name='accounts'"
                + " AND account_login=? AND (?='' OR server_name=?) LIMIT 2",
            (rs, i) -> parse(rs.getString(1)),
            login,
            server,
            server);
    var account = accounts.size() == 1 ? accounts.get(0) : mapper.createObjectNode();
    var snap = mapper.createObjectNode();
    for (var key : List.of("login", "server", "note", "direction", "anchorFloatingUsd"))
      snap.set(key, record.get(key));
    for (var key :
        List.of(
            "server",
            "name",
            "email",
            "currency",
            "equity",
            "balance",
            "credit",
            "floating",
            "margin",
            "marginFree",
            "marginLevel",
            "balanceUsd",
            "equityUsd",
            "floatingUsd",
            "creditUsd",
            "usdRate")) if (account.hasNonNull(key)) snap.set(key, account.get(key));
    snap.set("groupAtCapture", account.get("group"));
    snap.set("acctSnapTimeUtc", account.get("snapTimeUtc"));
    var now = Instant.now();
    var broker = BROKER.format(now);
    snap.put("status", account.isEmpty() ? "no_account" : "done");
    snap.put("actor", actor);
    snap.put("triggerAtBroker", broker);
    snap.put("capturedAtBroker", broker);
    snap.put("triggerAtUtc", now.toString());
    snap.put("capturedAtUtc", now.toString());
    boolean event = "events".equals(kind);
    snap.put("triggerType", event ? "transfer_event" : "stp_log");
    snap.put("triggerAction", deleted ? "delete" : "update");
    snap.set("triggerId", record.get("id"));
    snap.set("effectiveAt", record.get(event ? "eventTime" : "effectiveFrom"));
    snap.set("transferLots", record.get("transferredLots"));
    String fraction = event ? "fractionAfter" : "fractionA";
    snap.set("fractionBefore", before.get(fraction));
    if (!deleted) snap.set("fractionAfter", after.get(fraction));
    var positions = snap.putArray("positions");
    if (!account.isEmpty()) {
      String srv = account.path("server").asText();
      for (ObjectNode p :
          jdbc.query(
              "SELECT payload FROM report_row WHERE dataset='hub-open' AND section_name='positions'"
                  + " AND account_login=? AND server_name=? ORDER BY payload->>'$.ticket'",
              (rs, i) -> parse(rs.getString(1)),
              login,
              srv)) {
        var pos = positions.addObject();
        for (var key :
            List.of(
                "ticket",
                "symbol",
                "direction",
                "priceOpen",
                "priceCurrent",
                "swap",
                "profit",
                "profitUsd",
                "currency",
                "comment")) pos.set(key, p.get(key));
        pos.set("lots", p.get("volume"));
        pos.set("openTime", p.get("openTimeUtc"));
        pos.set("sl", p.get("priceSL"));
        pos.set("tp", p.get("priceTP"));
      }
    }
    snap.put("positionsCount", positions.size());
    jdbc.update("INSERT INTO demo_attribution_snapshot(payload) VALUES(?)", snap.toString());
  }
}
