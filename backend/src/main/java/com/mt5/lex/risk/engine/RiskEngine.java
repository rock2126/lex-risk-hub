package com.mt5.lex.risk.engine;

import tools.jackson.databind.*;
import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.JsonValues;
import com.mt5.lex.risk.SymbolCategories;
import com.mt5.lex.risk.rules.SourceRequirements;
import com.mt5.lex.risk.source.Mt5DailyPositions;
import com.mt5.lex.risk.source.Mt5SymbolDirectory;
import com.mt5.lex.risk.source.NativeQuotes;
import com.mt5.lex.risk.source.SnapshotSlippage;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class RiskEngine {
  private static final Set<Integer> EVENT_TYPES = Set.of(1, 2, 3, 4, 8, 9, 10, 11, 19);
  private static final Set<Integer> PORTFOLIO_TYPES = Set.of(5, 6, 7, 12, 13, 20, 21, 23);
  private static final Set<Integer> CROSS_TYPES = Set.of(22, 66, 69, 77, 79);

  private record Config(
      long id, long revision, int type, String name, String priority, ObjectNode data) {}

  public record Result(int accepted, int duplicates, int alerts) {}

  private final JdbcTemplate jdbc;
  private final ObjectMapper mapper;
  private final JsonValues json;
  private final Mt5SymbolDirectory symbols;
  private final SymbolCategories categories;
  private final SnapshotSlippage slippage;
  private final Mt5DailyPositions dailyPositions;

  public RiskEngine(
      JdbcTemplate jdbc,
      ObjectMapper mapper,
      JsonValues json,
      Mt5SymbolDirectory symbols,
      SymbolCategories categories,
      SnapshotSlippage slippage,
      Mt5DailyPositions dailyPositions) {
    this.dailyPositions = dailyPositions;
    this.slippage = slippage;
    this.jdbc = jdbc;
    this.symbols = symbols;
    this.categories = categories;
    this.mapper = mapper;
    this.json = json;
  }

  @Transactional
  public Result ingest(long source, List<ObjectNode> inputs) {
    return ingest(source, inputs, false, false);
  }

  @Transactional
  public Result collect(long source, List<ObjectNode> inputs, boolean baseline) {
    return ingest(source, inputs, baseline, true);
  }

  /**
   * Import history without changing current positions, sending alerts, or advancing the live
   * cursor.
   */
  @Transactional
  public void importHistory(long source, List<ObjectNode> inputs) {
    storeExecutionQuotes(source, inputs);
    var rows = new ArrayList<Object[]>();
    for (var input : inputs) {
      var event = MarketEvent.from(input);
      rows.add(
          new Object[] {
            source,
            event.id(),
            Timestamp.from(event.time()),
            event.kind(),
            event.login(),
            event.symbol(),
            event.data().toString(),
            hash(input)
          });
    }
    jdbc.batchUpdate(
        """
INSERT INTO live_observation(source_id,event_id,observed_at,kind,account_login,symbol,payload,input_hash)
VALUES(?,?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE event_id=VALUES(event_id)
""",
        rows);
  }

  private void storeExecutionQuotes(long source, List<ObjectNode> inputs) {
    if (source != 103) return;
    var quotes = new ArrayList<Object[]>();
    for (var input : inputs) {
      var bid = input.path("marketBid");
      var ask = input.path("marketAsk");
      if (!input.path("kind").asText().matches("open|close")
          || input.path("eventId").asText().endsWith(":in")
          || !bid.isNumber()
          || bid.decimalValue().signum() <= 0
          || !ask.isNumber()
          || ask.decimalValue().compareTo(bid.decimalValue()) < 0) continue;
      Instant at = Instant.parse(input.required("timeUtc").asText());
      long micros = at.getEpochSecond() * 1_000_000 + at.getNano() / 1000;
      quotes.add(
          new Object[] {
            source,
            input.required("symbol").asText(),
            micros,
            input.required("ticket").asText(),
            bid.decimalValue(),
            ask.decimalValue()
          });
    }
    jdbc.batchUpdate(
        """
INSERT INTO execution_quote(source_id,symbol,time_micro,sequence_no,bid,ask) VALUES(?,?,?,?,?,?)
ON DUPLICATE KEY UPDATE sequence_no=VALUES(sequence_no)
""",
        quotes);
  }

  private Result ingest(
      long source, List<ObjectNode> inputs, boolean baseline, boolean fromAdapter) {
    if (!fromAdapter && inputs.size() > 5000) throw bad("Maximum 5000 events per transaction");
    if (!lockSource(source)) throw conflict("Source disabled");
    if (fromAdapter) storeExecutionQuotes(source, inputs);
    var ordered = new ArrayList<>(inputs);
    ordered.sort(Comparator.comparing(n -> Instant.parse(n.required("timeUtc").asText())));
    var rules = rules(source);
    var mappings =
        !baseline
                && rules.stream()
                    .anyMatch(
                        r ->
                            r.type() == 3
                                && "category"
                                    .equals(r.data().path("params").path("aggregation").asText()))
            ? categories.forSource(source)
            : SymbolCategories.Rules.EMPTY;
    int accepted = 0, duplicates = 0, alerts = 0;
    Timestamp watermark =
        jdbc.queryForObject(
            "SELECT MAX(observed_at) FROM live_observation WHERE source_id=?",
            Timestamp.class,
            source);
    for (ObjectNode input : ordered) {
      String eventId = input.path("eventId").asText("");
      String hash = hash(input);
      var existing =
          jdbc.queryForList(
              "SELECT input_hash FROM live_observation WHERE source_id=? AND event_id=?",
              String.class,
              source,
              eventId);
      if (!existing.isEmpty()) {
        if (!fromAdapter && !existing.get(0).equals(hash))
          throw conflict("Event ID already has different content");
        duplicates++;
        continue;
      }
      MarketEvent event = normalize(source, input);
      boolean late = watermark != null && event.time().isBefore(watermark.toInstant());
      if (late && !fromAdapter) throw conflict("Event precedes the committed source watermark");
      jdbc.update(
          """
INSERT INTO live_observation(source_id,event_id,observed_at,kind,account_login,symbol,payload,input_hash)
VALUES(?,?,?,?,?,?,?,?)
""",
          source,
          event.id(),
          Timestamp.from(event.time()),
          event.kind(),
          event.login(),
          event.symbol(),
          event.data().toString(),
          hash);
      if (!late) project(source, event);
      accepted++;
      if (!baseline)
        alerts +=
            evaluate(
                source,
                fromAdapter
                    ? rules.stream().filter(r -> EVENT_TYPES.contains(r.type())).toList()
                    : rules,
                event,
                mappings);
    }
    return new Result(accepted, duplicates, alerts);
  }

  @Transactional
  public boolean nativeQuotes(
      long source,
      int feedId,
      String owner,
      String generation,
      int subscribed,
      List<NativeQuotes.Tick> batch,
      List<NativeQuotes.Watch> watches,
      Instant now) {
    if (!lockSource(source)) return false;
    if (!owner.equals(
        jdbc.queryForObject(
            "SELECT owner FROM native_quote_feed WHERE id=? FOR UPDATE", String.class, feedId)))
      return false;
    var active = rules(source);
    var latest = new LinkedHashMap<String, MarketEvent>();
    var rows = new ArrayList<Object[]>();
    for (var tick : batch) {
      var node =
          mapper
              .createObjectNode()
              .put("eventId", "quote:" + generation + ":" + tick.seq())
              .put("kind", "tick")
              .put("symbol", tick.symbol())
              .put("timeUtc", tick.broker().toString())
              .put("receivedUtc", tick.received().toString())
              .put("point", tick.point())
              .put("quoteCurrency", tick.currency())
              .put("bid", tick.bid())
              .put("ask", tick.ask());
      var event = MarketEvent.from(node);
      latest.put(tick.symbol(), event);
      rows.add(
          new Object[] {
            generation,
            tick.seq(),
            tick.symbol(),
            tick.received().toEpochMilli(),
            tick.broker().toEpochMilli(),
            tick.bid(),
            tick.ask()
          });
    }
    jdbc.batchUpdate(
        "INSERT INTO native_quote_tick(generation,seq,symbol,received_ms,broker_ms,bid,ask)"
            + " VALUES(?,?,?,?,?,?,?)",
        rows);
    for (var event : latest.values()) project(source, event);
    var clock =
        MarketEvent.from(
            mapper
                .createObjectNode()
                .put("eventId", "clock")
                .put("kind", "clock")
                .put("timeUtc", now.toString()));
    for (var rule : active) {
      if (rule.type() == 80 && feedId == 1 && !latest.isEmpty()) {
        compareQuotes(rule, latest, now);
      } else if (rule.type() == 6) {
        for (var watch : watches) {
          var since = watch.silenceStart();
          var data =
              mapper
                  .createObjectNode()
                  .put("symbol", watch.symbol())
                  .put("timeUtc", since.toString())
                  .put("kind", "tick");
          var sample = new MarketEvent("quote-clock", "tick", since, "", watch.symbol(), data);
          var w = new RuleWindow(rule.data(), List.of(), List.of(sample), clock);
          for (var hit : PortfolioRules.evaluate(6, w)) report(source, rule, now, hit);
        }
      } else if (rule.type() == 11) {
        long window = rule.data().path("params").path("timeWindowSec").asLong() * 1000L;
        if (batch.isEmpty()) continue;
        var ranges = quoteRanges(generation, window, batch);
        for (var tick : batch) {
          var event = latest.get(tick.symbol());
          if (!RuleScope.matches(rule.data(), event, false)) continue;
          var range = ranges.get(tick.seq());
          var params = rule.data().path("params");
          if (range.count() < params.path("minTicksInWindow").asInt(1)) continue;
          double lo = range.low(), hi = range.high();
          double move = TradeRules.quoteMove(params, lo, hi, tick.point());
          if (move >= params.path("maxFluctuation").asDouble()) {
            var data =
                event
                    .data()
                    .deepCopy()
                    .put("eventId", "quote:" + generation + ":" + tick.seq())
                    .put("timeUtc", tick.broker().toString())
                    .put("receivedUtc", tick.received().toString())
                    .put("bid", tick.bid())
                    .put("ask", tick.ask())
                    .put("windowMinBid", lo)
                    .put("windowMaxBid", hi)
                    .put("windowTicks", range.count());
            report(
                source,
                rule,
                tick.broker(),
                new RuleWindow.Hit(tick.symbol(), move, MarketEvent.from(data), "报价波动"));
          }
        }
      }
    }
    jdbc.update(
        """
UPDATE native_quote_feed SET state=IF(?=0 AND (generation<>? OR state='WAITING_TICK'),'WAITING_TICK','STREAMING'),generation=?,
heartbeat=UTC_TIMESTAMP(3),subscribed=?,tick_count=tick_count+? WHERE id=?
""",
        batch.size(),
        generation,
        generation,
        subscribed,
        batch.size(),
        feedId);
    jdbc.update(
        """
UPDATE risk_source SET last_success_at=UTC_TIMESTAMP(3),last_error=NULL,
source_as_of=COALESCE(GREATEST(COALESCE(source_as_of,'1970-01-01'),?),source_as_of) WHERE id=?
""",
        batch.stream()
            .map(NativeQuotes.Tick::broker)
            .max(Instant::compareTo)
            .map(Timestamp::from)
            .orElse(null),
        source);
    return true;
  }

  private void compareQuotes(Config rule, Map<String, MarketEvent> primary, Instant now) {
    // Use only quotes from the current reference connection. The primary events originate
    // from the connection whose lease was checked in this transaction.
    var references =
        jdbc.query(
            """
SELECT i.payload FROM native_quote_feed f JOIN risk_source s ON s.id=? AND s.active
JOIN engine_inventory i ON i.source_id=s.id AND i.kind='tick'
WHERE f.id=2 AND f.state='STREAMING' AND f.heartbeat>=UTC_TIMESTAMP(3)-INTERVAL 15 SECOND
  AND i.payload->>'$.eventId' LIKE CONCAT('quote:',f.generation,':%')
""",
            (rs, n) -> MarketEvent.from((ObjectNode) json.parse(rs.getString(1))),
            NativeQuotes.REFERENCE);
    var params = rule.data().path("params");
    for (var ref : references) {
      var quote = primary.get(ref.symbol());
      if (quote == null
          || !RuleScope.matches(rule.data(), quote, false)
          || !QuoteComparison.comparable(
              quote, ref, now, params.path("maxAgeSec").asInt(), params.path("maxSkewMs").asInt()))
        continue;
      double bps = QuoteComparison.deviationBps(quote, ref);
      if (Math.abs(bps) < params.path("deviationBps").asDouble()) continue;
      var data = quote.data().deepCopy();
      data.put("primarySourceId", NativeQuotes.SOURCE)
          .put("referenceSourceId", NativeQuotes.REFERENCE);
      data.set("referenceQuote", ref.data());
      data.put("primaryMid", QuoteComparison.mid(quote))
          .put("referenceMid", QuoteComparison.mid(ref));
      report(
          NativeQuotes.SOURCE,
          rule,
          now,
          new RuleWindow.Hit(quote.symbol(), bps, MarketEvent.from(data), "行情中间价偏离 (bp)"));
    }
  }

  private record QuoteRange(int count, double low, double high) {}

  private Map<Long, QuoteRange> quoteRanges(
      String generation, long window, List<NativeQuotes.Tick> batch) {
    var ranges = new HashMap<Long, QuoteRange>();
    // All rows of this connection's batch were committed together. The sequence predicate also
    // prevents a later tick at the same broker millisecond from leaking into an earlier alert.
    jdbc.query(
        """
        SELECT t.seq,COUNT(*),MIN(h.bid),MAX(h.bid)
        FROM native_quote_tick t JOIN native_quote_tick h
          ON h.generation=t.generation AND h.symbol=t.symbol
          AND h.broker_ms BETWEEN CAST(t.broker_ms AS SIGNED)-? AND t.broker_ms AND h.seq<=t.seq
        WHERE t.generation=? AND t.seq BETWEEN ? AND ? GROUP BY t.seq
        """,
        rs -> {
          ranges.put(rs.getLong(1), new QuoteRange(rs.getInt(2), rs.getDouble(3), rs.getDouble(4)));
        },
        window,
        generation,
        batch.get(0).seq(),
        batch.get(batch.size() - 1).seq());
    return ranges;
  }

  @Transactional
  public void tick(long source, Instant now) {
    tick(source, now, null);
  }

  @Transactional
  public void tick(long source, Instant now, ObjectNode cursor) {
    if (!lockSource(source)) return;
    var marker =
        mapper
            .createObjectNode()
            .put("eventId", "clock")
            .put("timeUtc", now.toString())
            .put("kind", "clock");
    var activeRules = rules(source);
    if (source == 103
        && Boolean.TRUE.equals(
            jdbc.queryForObject(
                """
SELECT EXISTS(SELECT 1 FROM live_rule_template WHERE source_id=103)
AND (NOT EXISTS(SELECT 1 FROM mt5_history_cursor) OR EXISTS(SELECT 1 FROM mt5_history_cursor WHERE NOT complete))
""",
                Boolean.class))) {
      activeRules =
          activeRules.stream()
              .filter(r -> r.type() == 74 || r.type() == 12 || historyKinds(r.type()).isEmpty())
              .toList();
    }
    if (source == 103 && cursor != null) {
      if (cursor.hasNonNull("_dayStart")) marker.set("dayStart", cursor.get("_dayStart"));
      // A completed partition only establishes inactivity from its first verified trade.
      if (cursor.hasNonNull("_historyFrom") && partitionsComplete(cursor))
        marker.set("historyFrom", cursor.get("_historyFrom"));
    }
    evaluate(source, activeRules, MarketEvent.from(marker), SymbolCategories.Rules.EMPTY);
  }

  private boolean partitionsComplete(ObjectNode cursor) {
    var complete =
        new HashSet<>(
            jdbc.queryForList(
                "SELECT partition_name FROM mt5_history_cursor WHERE complete", String.class));
    for (var fields = cursor.propertyNames().iterator(); fields.hasNext(); ) {
      String name = fields.next();
      if (name.startsWith("mt5_deals_") && !complete.contains(name)) return false;
    }
    return !complete.isEmpty();
  }

  /**
   * SQL snapshots are authoritative for current inventory even when historical fills arrive late.
   */
  @Transactional
  public void replaceSnapshotInventory(
      long source, List<com.mt5.lex.risk.source.SourceAdapter.Item> items) {
    jdbc.update("DELETE FROM engine_inventory WHERE source_id=?", source);
    var rows = new ArrayList<Object[]>();
    for (var item : items) {
      if (!Set.of("account", "position", "pending").contains(item.kind())) continue;
      MarketEvent event = MarketEvent.from(item.data());
      String key =
          item.kind().equals("position")
              ? event.login() + "|" + event.text("positionId")
              : item.key();
      rows.add(new Object[] {source, item.kind(), key, event.data().toString()});
    }
    jdbc.batchUpdate(
        "INSERT INTO engine_inventory(source_id,kind,item_key,payload) VALUES(?,?,?,?)", rows);
  }

  /** Save the account samples needed by sustained margin and equity drawdown windows. */
  @Transactional
  public void recordSnapshotAccounts(
      long source, List<com.mt5.lex.risk.source.SourceAdapter.Item> items, Instant asOf) {
    var accountRules =
        rules(source).stream().filter(rule -> rule.type() == 21 || rule.type() == 23).toList();
    if (accountRules.isEmpty()) return;
    var samples = new ArrayList<Object[]>();
    for (var item : items) {
      if (!item.kind().equals("account")) continue;
      var input =
          item.data()
              .deepCopy()
              .put("eventId", "account:" + item.login() + ":" + asOf.toEpochMilli());
      var account = MarketEvent.from(input);
      if (accountRules.stream().noneMatch(rule -> RuleScope.matches(rule.data(), account, true)))
        continue;
      samples.add(
          new Object[] {
            source,
            account.id(),
            Timestamp.from(asOf),
            account.login(),
            account.data().toString(),
            hash(input)
          });
    }
    jdbc.batchUpdate(
        """
INSERT INTO live_observation(source_id,event_id,observed_at,kind,account_login,payload,input_hash)
VALUES(?,?,?,'account',?,?,?) ON DUPLICATE KEY UPDATE event_id=VALUES(event_id)
""",
        samples);
  }

  /** Serialize source changes and event evaluation against the current enabled state. */
  private boolean lockSource(long source) {
    return jdbc
        .queryForList("SELECT active FROM risk_source WHERE id=? FOR UPDATE", Boolean.class, source)
        .stream()
        .findFirst()
        .orElseThrow(() -> bad("Unknown source"));
  }

  private List<Config> rules(long source) {
    return jdbc.query(
        "SELECT r.id,r.revision,r.rule_type,r.name,r.priority,r.config,s.intake"
            + " FROM risk_rule r JOIN risk_source s ON s.id=r.source_id"
            + " WHERE r.source_id=? AND r.enabled=true ORDER BY r.id",
        (rs, i) ->
            SourceRequirements.missing(source, rs.getString(7)).containsKey(rs.getInt(3))
            ? null : new Config(
                rs.getLong(1),
                rs.getLong(2),
                rs.getInt(3),
                rs.getString(4),
                rs.getString(5),
                (ObjectNode) json.parse(rs.getString(6))),
        source).stream().filter(Objects::nonNull).toList();
  }

  private MarketEvent normalize(long source, ObjectNode input) {
    ObjectNode row = input.deepCopy();
    String login = row.path("login").asText("");
    if (!login.isEmpty()) {
      var previous = inventoryItem(source, "account", login);
      if (previous != null)
        for (String field :
            List.of(
                "group",
                "currency",
                "tzOffsetMin",
                "tradingDayStartHour",
                "isDemo",
                "isTest",
                "standardLotDivisor")) {
          if (!row.has(field) && previous.has(field)) row.set(field, previous.get(field));
        }
    }
    if ("close".equals(row.path("kind").asText())) {
      var position =
          inventoryItem(
              source,
              "position",
              login + "|" + row.path("positionId").asText(row.path("ticket").asText()));
      if (position != null)
        for (String field : List.of("openTimeUtc", "priceOpen", "point", "unitsPerLot")) {
          if (!row.has(field) && position.has(field)) row.set(field, position.get(field));
        }
    }
    return MarketEvent.from(row);
  }

  private ObjectNode inventoryItem(long source, String kind, String id) {
    return jdbc
        .query(
            "SELECT payload FROM engine_inventory WHERE source_id=? AND kind=? AND item_key=?",
            (rs, i) -> (ObjectNode) json.parse(rs.getString(1)),
            source,
            kind,
            id)
        .stream()
        .findFirst()
        .orElse(null);
  }

  private void project(long source, MarketEvent event) {
    String kind = event.kind(), key;
    ObjectNode row = event.data().deepCopy();
    switch (kind) {
      case "account" -> key = event.login();
      case "tick" -> key = event.symbol();
      case "open", "trigger", "position", "close" -> {
        key = event.login() + "|" + event.text("positionId");
        if (key.length() > 180) throw bad("Position identity too long");
        kind = "position";
        if (event.kind().equals("close")) {
          var existing = inventoryItem(source, kind, key);
          if (existing == null) return;
          row = existing;
          row.put(
              "lots",
              existing
                  .get("lots")
                  .decimalValue()
                  .subtract(event.data().get("lots").decimalValue()));
        }
        if (row.path("lots").asDouble() <= 0) {
          jdbc.update(
              "DELETE FROM engine_inventory WHERE source_id=? AND kind=? AND item_key=?",
              source,
              kind,
              key);
          return;
        }
        row.put("kind", "position");
      }
      default -> {
        return;
      }
    }
    jdbc.update(
        """
        INSERT INTO engine_inventory(source_id,kind,item_key,payload) VALUES(?,?,?,?)
        ON DUPLICATE KEY UPDATE payload=VALUES(payload)
        """,
        source,
        kind,
        key,
        row.toString());
  }

  private int evaluate(
      long source, List<Config> rules, MarketEvent event, SymbolCategories.Rules mappings) {
    List<Config> due = new ArrayList<>();
    for (var rule : rules) {
      if (EVENT_TYPES.contains(rule.type())) {
        if (!event.kind().equals("clock") && applicable(rule.type(), event)) due.add(rule);
      } else if (periodicDue(rule, event)) due.add(rule);
    }
    if (due.isEmpty()) return 0;
    var history = history(source, event, due);
    var paths = source == 103 ? symbols.paths() : Map.<String, String>of();
    if (source == 103) {
      for (var row : history) applySymbolPath(row, paths);
      applySymbolPath(event, paths);
    }
    // Shared only within this evaluation and transaction. Event-only rules never read inventory.
    var inventory =
        org.springframework.util.function.SingletonSupplier.of(() -> {
          var rows = jdbc.query(
              "SELECT payload FROM engine_inventory WHERE source_id=?",
              (rs, i) -> MarketEvent.from((ObjectNode) json.parse(rs.getString(1))),
              source);
          if (source == 103) for (var row : rows) applySymbolPath(row, paths);
          return rows;
        });
    int count = 0;
    for (var rule : due) {
      var window = new RuleWindow(rule.data(), history, inventory, event);
      if (source == 103 && rule.type() == 12) {
        if (!event.data().hasNonNull("dayStart")) continue;
        Instant start = Instant.parse(event.text("dayStart"));
        if (event.text("historyFrom").isEmpty()
            || Instant.parse(event.text("historyFrom")).isAfter(start)) {
          saveCoverage(
              rule,
              event,
              mapper
                  .createObjectNode()
                  .put("state", "WAITING_HISTORY")
                  .put("historyFrom", event.text("historyFrom")));
          continue;
        }
        var marks = new HashMap<String, SnapshotDailyPnl.Opening>();
        jdbc.query(
            "SELECT position_key,lots,profit_usd FROM mt5_opening_valuation WHERE source_id=? AND"
                + " day_start=?",
            rs -> {
              marks.put(
                  rs.getString(1),
                  new SnapshotDailyPnl.Opening(rs.getBigDecimal(2), rs.getDouble(3)));
            },
            source,
            Timestamp.from(start));
        var daily =
            window.option("mode").equals("full")
                ? dailyPositions.preceding(start)
                : Map.<String, Mt5DailyPositions.Mark>of();
        var result = SnapshotDailyPnl.evaluate(window, start, marks, daily);
        var coverage =
            mapper
                .createObjectNode()
                .put("state", result.missing().isEmpty() ? "READY" : "MISSING_MARKS");
        coverage.put("historyFrom", event.text("historyFrom"));
        coverage.set("coveredSymbols", mapper.valueToTree(result.covered()));
        coverage.set("missingSymbols", mapper.valueToTree(result.missing()));
        saveCoverage(rule, event, coverage);
        for (var hit : result.hits()) if (report(source, rule, event.time(), hit)) count++;
        continue;
      }
      if (source == 103 && rule.type() == 74) {
        var start = event.time().minusSeconds(dormancyWindow(rule.data().path("params")));
        String from = event.text("historyFrom");
        boolean enough = !from.isEmpty() && !Instant.parse(from).isAfter(start);
        var coverage =
            mapper
                .createObjectNode()
                .put("state", enough ? "READY" : "WAITING_HISTORY")
                .put("requiredFrom", start.toString())
                .put("historyFrom", from);
        if (!from.isEmpty())
          coverage.put(
              "readyAt",
              Instant.parse(from)
                  .plusSeconds(dormancyWindow(rule.data().path("params")))
                  .toString());
        long eligible =
            window.accounts().stream()
                .filter(
                    a ->
                        !a.text("createdAt").isEmpty()
                            && !Instant.parse(a.text("createdAt")).isAfter(start))
                .count();
        var candidates = PerformanceRules.evaluate(74, window);
        boolean allRegistrationsKnown =
            window.accounts().stream().allMatch(a -> !a.text("createdAt").isEmpty());
        coverage.put("ageEligible", eligible);
        // Younger accounts cannot meet the threshold even if their entire ledger is unavailable.
        // With complete recent activity, any possible alert still requires the full inactivity
        // proof.
        if (allRegistrationsKnown && eligible == 0) coverage.put("state", "NO_ELIGIBLE_ACCOUNTS");
        saveCoverage(rule, event, coverage);
        if (enough) for (var hit : candidates) if (report(source, rule, event.time(), hit)) count++;
        continue;
      }
      var hits =
          source == 103 && rule.type() == 79
              ? SnapshotSlippageRule.evaluate(
                  window,
                  slippage.load(
                      event.time(), rule.data().path("params").path("windowDays").asInt()),
                  symbols.paths())
              : EVENT_TYPES.contains(rule.type())
                  ? TradeRules.evaluate(rule.type(), window, mappings)
                  : PORTFOLIO_TYPES.contains(rule.type())
                      ? PortfolioRules.evaluate(rule.type(), window)
                      : CROSS_TYPES.contains(rule.type())
                          ? CrossAccountRules.evaluate(rule.type(), window)
                          : PerformanceRules.evaluate(rule.type(), window);
      for (var hit : hits) if (report(source, rule, event.time(), hit)) count++;
    }
    return count;
  }

  private void saveCoverage(Config rule, MarketEvent event, ObjectNode details) {
    jdbc.update(
        """
INSERT INTO rule_scan_coverage(rule_id,revision,evaluated_at,coverage) VALUES(?,?,?,?)
ON DUPLICATE KEY UPDATE revision=VALUES(revision),evaluated_at=VALUES(evaluated_at),coverage=VALUES(coverage)
""",
        rule.id(),
        rule.revision(),
        Timestamp.from(event.time()),
        details.toString());
  }

  private void applySymbolPath(MarketEvent event, Map<String, String> paths) {
    var path = paths.get(event.symbol());
    if (path != null) event.data().put("symbolPath", path);
  }

  private boolean applicable(int type, MarketEvent e) {
    return switch (type) {
      case 1, 2, 9, 19 -> e.open();
      case 3, 8 -> e.open() || e.kind().equals("pending");
      case 4 -> e.kind().equals("close");
      case 10 -> e.kind().equals("balance");
      case 11 -> e.kind().equals("tick");
      default -> false;
    };
  }

  private boolean periodicDue(Config rule, MarketEvent event) {
    Instant now = event.time();
    var p = rule.data().path("params");
    int seconds = rule.type() == 21 ? 3600 : 1;
    for (String key :
        List.of("evalIntervalSec", "calcFrequencySec", "intervalSec", "scanIntervalSec"))
      if (p.hasNonNull(key)) {
        seconds = p.get(key).asInt();
        break;
      }
    var previous =
        jdbc.queryForList(
            "SELECT evaluated_at FROM rule_evaluation WHERE rule_id=? AND revision=?",
            Timestamp.class,
            rule.id(),
            rule.revision());
    if (seconds <= 0) return false;
    if (!previous.isEmpty() && now.isBefore(previous.get(0).toInstant().plusSeconds(seconds))) {
      if (rule.data().path("dataSourceId").asLong() != 103
          || (rule.type() != 12 && rule.type() != 74)) return false;
      // Backfill can finish while the broker clock is stationary. Re-evaluate immediately when
      // a verified history boundary appears or moves, including after upgrades.
      var stored =
          jdbc.queryForList(
              "SELECT coverage FROM rule_scan_coverage WHERE rule_id=? AND revision=?",
              String.class,
              rule.id(),
              rule.revision());
      if (!stored.isEmpty()
          && json.parse(stored.get(0))
              .path("historyFrom")
              .asText("")
              .equals(event.text("historyFrom"))) return false;
    }
    jdbc.update(
        """
        INSERT INTO rule_evaluation(rule_id,revision,evaluated_at) VALUES(?,?,?)
        ON DUPLICATE KEY UPDATE revision=VALUES(revision),evaluated_at=VALUES(evaluated_at)
        """,
        rule.id(),
        rule.revision(),
        Timestamp.from(now));
    return true;
  }

  private static long dormancyWindow(JsonNode params) {
    return params.path("dormantDays").asLong() * 86400
        + params.path("activityHours").asLong() * 3600;
  }

  private List<MarketEvent> history(long source, MarketEvent event, List<Config> due) {
    var lookback = new LinkedHashMap<String, Long>();
    for (var rule : due) {
      if (source == 103 && rule.type() == 79) continue;
      long seconds = 0;
      var p = rule.data().path("params");
      long days =
          Math.max(
              p.path("windowDays").asLong(),
              Math.max(p.path("baselineDays").asLong(), p.path("dormantDays").asLong()));
      if (days > 0) seconds = Math.max(seconds, (days + 2) * 86400);
      long hours = Math.max(p.path("windowHours").asLong(), p.path("activityHours").asLong());
      if (hours > 0) seconds = Math.max(seconds, (hours + 2) * 3600);
      for (String key :
          List.of("timeWindowSec", "windowSec", "durationSec", "maxReverseIntervalSec"))
        seconds = Math.max(seconds, p.path(key).asLong() + 1);
      if (rule.type() == 74) seconds = Math.max(seconds, dormancyWindow(p));
      if (rule.type() == 10 || rule.type() == 12) seconds = Math.max(seconds, 86400 * 2);

      for (String kind : historyKinds(rule.type())) lookback.merge(kind, seconds, Math::max);
      if (source == 103 && rule.type() == 12) lookback.merge("open", seconds, Math::max);
    }
    if (lookback.isEmpty()) return List.of();
    var conditions = new StringJoiner(" OR ");
    var args = new ArrayList<Object>();
    args.add(source);
    args.add(Timestamp.from(event.time()));
    lookback.forEach(
        (kind, seconds) -> {
          conditions.add("(kind=? AND observed_at>=?)");
          args.add(kind);
          args.add(Timestamp.from(event.time().minusSeconds(seconds)));
        });
    return jdbc.query(
        "SELECT payload FROM live_observation WHERE source_id=? AND observed_at<=? AND ("
            + conditions
            + ") ORDER BY observed_at,event_id",
        (rs, i) -> MarketEvent.from((ObjectNode) json.parse(rs.getString(1))),
        args.toArray());
  }

  private List<String> historyKinds(int type) {
    return switch (type) {
      case 3 -> List.of("open", "trigger", "pending");
      case 9, 12, 64, 65, 67, 70, 71, 73 -> List.of("close");
      case 10 -> List.of("balance");
      case 11 -> List.of("tick");
      case 19 -> List.of("open", "trigger", "close");
      case 22 -> List.of("open", "trigger");
      case 21 -> List.of("account", "balance");
      case 23 -> List.of("account");
      case 68, 72, 74, 75, 76, 77, 78, 79 -> List.of("open", "trigger", "close", "balance");
      default -> List.of();
    };
  }

  private record Trigger(Instant sentAt, int count, String metric, String cycle) {}

  private boolean report(long source, Config rule, Instant time, RuleWindow.Hit hit) {
    String dimension = hit.dimension();
    if (dimension.length() > 200) dimension = hash(mapper.getNodeFactory().textNode(dimension));
    var states =
        jdbc.query(
            "SELECT sent_at,sent_count,metric,cycle_key FROM rule_trigger WHERE rule_id=? AND"
                + " revision=? AND dimension_key=?",
            (rs, i) ->
                new Trigger(
                    rs.getTimestamp(1).toInstant(), rs.getInt(2), rs.getString(3), rs.getString(4)),
            rule.id(),
            rule.revision(),
            dimension);
    int count = 0;
    String metric = Double.toString(hit.value());
    String reminderMetric = metric;
    int cooldown = rule.data().path("reportIntervalSec").asInt();
    String cycle = null;
    if (rule.type() == 6) {
      reminderMetric = hit.evidence().time().toString();
      int escalate = rule.data().path("params").path("escalateSec").asInt();
      if (escalate == 0) cycle = reminderMetric;
      cooldown = Math.max(cooldown, escalate);
    }
    if (rule.type() == 7)
      cooldown = Math.max(cooldown, rule.data().path("params").path("alertCooldownSec").asInt());
    if (rule.type() == 13) cycle = metric + "|" + hit.evidence().businessDay();
    if (!states.isEmpty()) {
      var old = states.get(0);
      if (cycle != null && cycle.equals(old.cycle())) return false;
      if (time.isBefore(old.sentAt().plusSeconds(cooldown))) return false;
      if (!rule.data().path("resetOnValueChange").asBoolean()
          || reminderMetric.equals(old.metric())) count = old.count();
      int limit = rule.data().path("maxRemindCount").asInt();
      if (limit > 0 && count >= limit) return false;
    }
    var detail =
        mapper
            .createObjectNode()
            .put("dimension", hit.dimension())
            .put("metric", metric)
            .put("ruleVersion", rule.revision());
    detail.set("rule", rule.data());
    detail.set("event", hit.evidence().data());
    jdbc.update(
        """
INSERT INTO risk_alert(source_id,rule_id,rule_type,status,priority,summary,account_login,symbol,occurred_at,detail,data_mode)
VALUES(?,?,?,'pending',?,?,?,?,?,?,(SELECT mode FROM risk_source WHERE id=?))
""",
        source,
        rule.id(),
        rule.type(),
        rule.priority(),
        switch (rule.type()) {
          case 6 -> rule.name() + " · " + hit.evidence().symbol() + " 已连续 " + metric + " 秒未收到报价";
          case 11 -> TradeRules.quoteSummary(rule.name(), rule.data(), hit);
          default -> rule.name() + " · " + hit.reason() + " " + metric;
        },
        hit.evidence().login(),
        hit.evidence().symbol(),
        Timestamp.from(time),
        detail.toString(),
        source);
    // Both inserts belong to the event transaction. Historical fixture imports never enqueue
    // delivery.
    jdbc.update(
        """
        INSERT INTO alert_delivery(alert_id,channel,data_mode,config_revision)
        SELECT LAST_INSERT_ID(),c.channel,c.data_mode,c.revision FROM alert_channel c
        JOIN risk_source s ON s.mode=c.data_mode WHERE s.id=? AND c.enabled=TRUE
        """,
        source);
    jdbc.update(
        """
INSERT INTO rule_trigger(rule_id,revision,dimension_key,sent_at,sent_count,metric,cycle_key) VALUES(?,?,?,?,?,?,?)
ON DUPLICATE KEY UPDATE sent_at=VALUES(sent_at),sent_count=VALUES(sent_count),metric=VALUES(metric),cycle_key=VALUES(cycle_key)
""",
        rule.id(),
        rule.revision(),
        dimension,
        Timestamp.from(time),
        count + 1,
        reminderMetric,
        cycle);
    return true;
  }

  private String hash(JsonNode input) {
    try {
      return HexFormat.of()
          .formatHex(
              MessageDigest.getInstance("SHA-256")
                  .digest(canonical(input).toString().getBytes(StandardCharsets.UTF_8)));
    } catch (NoSuchAlgorithmException e) {
      throw new IllegalStateException(e);
    }
  }

  private JsonNode canonical(JsonNode input) {
    if (input.isObject()) {
      var sorted = mapper.createObjectNode();
      var keys = new TreeSet<String>();
      input.propertyNames().forEach(keys::add);
      keys.forEach(k -> sorted.set(k, canonical(input.get(k))));
      return sorted;
    }
    if (input.isArray()) {
      var array = mapper.createArrayNode();
      input.forEach(v -> array.add(canonical(v)));
      return array;
    }
    return input;
  }

  private static ResponseStatusException bad(String m) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, m);
  }

  private static ResponseStatusException conflict(String m) {
    return new ResponseStatusException(HttpStatus.CONFLICT, m);
  }
}
