package com.mt5.lex.risk.source;

import com.mt5.lex.risk.engine.RiskEngine;
import jakarta.annotation.PreDestroy;
import java.time.*;
import java.util.*;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.atomic.AtomicLong;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.trade.market.mt5.MT5API;
import org.trade.market.mt5.ProcessEvents;
import org.trade.market.mt5.Quote;
import org.trade.market.mt5.SymbolSessions;

/** Read-only client of the broker terminal. SQL remains the authority for trades and inventory. */
public class NativeQuotes {
  public record Tick(
      long seq,
      String symbol,
      Instant received,
      Instant broker,
      double bid,
      double ask,
      double point,
      String currency) {}

  public record Watch(String symbol, Instant since, Instant sessionStart) {
    public Instant silenceStart() {
      return since.isAfter(sessionStart) ? since : sessionStart;
    }
  }

  public static final long REFERENCE = 105;
  private final int feedId;
  private final long source;
  private final Map<String, String> currencies = new java.util.concurrent.ConcurrentHashMap<>();
  private final NativeQuoteConfiguration configurations;
  private final Mt5SnapshotDatabase snapshot;
  private final JdbcTemplate jdbc;
  private final RiskEngine engine;
  private final com.mt5.lex.risk.rules.LiveRuleTemplates templates;
  // A broker change gets a new source ID so historical alerts keep their original identity.
  public static final long SOURCE =
      Long.parseLong(System.getenv().getOrDefault("LEX_MT5_QUOTE_SOURCE_ID", "105"));
  private volatile ZoneOffset zone;
  private final String owner = UUID.randomUUID().toString();
  private final AtomicLong sequence = new AtomicLong();
  private final ArrayBlockingQueue<Tick> queue = new ArrayBlockingQueue<>(32768);
  private final Map<String, Instant> latest = new HashMap<>();
  private final Map<String, Double> points = new java.util.concurrent.ConcurrentHashMap<>();
  private volatile MT5API client;
  private volatile boolean overflow;
  private boolean provisioned;
  private boolean compareConfigured;
  private NativeQuoteConfiguration.Values configuration;
  private String generation;
  private Instant started, retry = Instant.EPOCH;

  public NativeQuotes(
      boolean reference,
      Mt5SnapshotDatabase snapshot,
      JdbcTemplate jdbc,
      RiskEngine engine,
      com.mt5.lex.risk.rules.LiveRuleTemplates templates,
      NativeQuoteConfiguration configurations) {
    this.feedId = reference ? 2 : 1;
    this.source = reference ? REFERENCE : SOURCE;
    this.configurations = configurations;
    this.snapshot = snapshot;
    this.jdbc = jdbc;
    this.engine = engine;
    this.templates = templates;
  }

  @Scheduled(fixedDelay = 1000)
  public synchronized void poll() {
    try {
      if (!Boolean.TRUE.equals(
          jdbc.queryForObject(
              "SELECT active FROM risk_source WHERE id=? AND mode='LIVE' AND intake='mt5-quotes'",
              Boolean.class,
              source))) {
        if (client != null) {
          jdbc.update(
              "UPDATE native_quote_feed SET owner='',state='DISCONNECTED' WHERE id=? AND owner=?",
              feedId,
              owner);
          disconnect();
        }
        return;
      }
      NativeQuoteConfiguration.Values selected =
          configurations.find(feedId, source).orElse(null);
      if (selected == null || !selected.ready()) {
        if (configuration != null) {
          disconnect();
          configuration = null;
          provisioned = false;
        }
        return;
      }
      if (!selected.equals(configuration)) {
        disconnect();
        configuration = selected;
        provisioned = false;
        retry = Instant.EPOCH;
      }
      boolean compare = configurations.referenceConfigured();
      if (!provisioned || compare != compareConfigured) {
        templates.provisionNative(source, configuration.server(), feedId == 2, compare);
        compareConfigured = compare;
        provisioned = true;
      }
      if (client == null) {
        if (Instant.now().isBefore(retry)) return;
        if (!claim()) return;
        connect(configuration);
      }
      MT5API api = client;
      if (overflow || !api.Connected()) throw new IllegalStateException("Disconnected");
      var now = Instant.now();
      var lastPacket = api.TimeOfLastMessageFromServer;
      if (lastPacket == null || lastPacket.isBefore(LocalDateTime.now().minusSeconds(45)))
        throw new IllegalStateException("Stale transport");
      var batch = new ArrayList<Tick>();
      queue.drainTo(batch, 4096);
      for (var tick : batch) latest.put(tick.symbol(), tick.received());
      // Never evaluate silence while received messages are waiting to be processed.
      var watches = new ArrayList<Watch>();
      if (queue.isEmpty())
        for (var entry : points.entrySet()) {
          var symbol = entry.getKey();
          var session = sessionStart(api.Symbols.Sessions.get(symbol), now, zone);
          if (session != null)
            watches.add(new Watch(symbol, latest.getOrDefault(symbol, started), session));
        }
      if (!engine.nativeQuotes(
          source, feedId, owner, generation, points.size(), batch, watches, now)) disconnect();
    } catch (Exception failure) {
      // The native client may include connection details in exception messages.
      org.slf4j.LoggerFactory.getLogger(getClass())
          .warn("MT5 quote connection interrupted ({})", failure.getClass().getSimpleName());
      jdbc.update(
          "UPDATE native_quote_feed SET state='DISCONNECTED',heartbeat=UTC_TIMESTAMP(3) WHERE id=?"
              + " AND owner=?",
          feedId,
          owner);
      disconnect();
      retry = Instant.now().plusSeconds(10);
    }
  }

  private boolean claim() {
    jdbc.update(
        "INSERT IGNORE INTO native_quote_feed(id,owner,generation,state,heartbeat)"
            + " VALUES(?,?,'','CONNECTING',UTC_TIMESTAMP(3))",
        feedId,
        owner);
    return jdbc.update(
            """
            UPDATE native_quote_feed SET owner=?,state='CONNECTING',heartbeat=UTC_TIMESTAMP(3)
            WHERE id=? AND (owner=? OR owner='' OR heartbeat<UTC_TIMESTAMP(3)-INTERVAL 90 SECOND)
            """,
            owner,
            feedId,
            owner)
        > 0;
  }

  private void connect(NativeQuoteConfiguration.Values settings) throws Exception {
    long login = Long.parseLong(settings.login());
    String server = settings.server();
    var api =
        new MT5API(
            login,
            settings.password(),
            settings.host(),
            settings.port());
    client = api;
    api.ConnectTimeout = 20000;
    api.ProcessEventsIn = ProcessEvents.SingleThread;
    api.Connect();
    if (!api.Connected()
        || api.Account.Login != login
        || !server.equals(api.ServerDetails.getKey().ServerName))
      throw new IllegalStateException("Broker identity mismatch");
    zone = ZoneOffset.ofTotalSeconds(Math.multiplyExact(api.ServrTimeZoneInMinutes(), 60));
    String selection = settings.symbols().trim();
    var targets = new TreeSet<String>();
    if ("@snapshot".equals(selection)) {
      targets.addAll(
          snapshot.read(
              conn ->
                  TradingDatabase.rows(conn, "SELECT Symbol FROM mt5_symbols").stream()
                      .map(r -> r.get("Symbol").toString())
                      .toList()));
    } else {
      Arrays.stream(selection.split(","))
          .map(String::trim)
          .filter(s -> !s.isEmpty())
          .forEach(targets::add);
    }
    generation = UUID.randomUUID().toString();
    var subscriptions = new ArrayList<Object[]>();
    for (String symbol : targets) {
      var info = api.Symbols.Exist(symbol) ? api.Symbols.GetInfo(symbol) : null;
      boolean valid = info != null && Double.isFinite(info.Points) && info.Points > 0;
      if (valid) {
        points.put(symbol, info.Points);
        currencies.put(symbol, Objects.toString(info.ProfitCurrency, "").strip());
      }
      subscriptions.add(
          new Object[] {feedId, symbol, generation, valid ? "SUBSCRIBED" : "UNAVAILABLE"});
    }
    if (points.isEmpty()) throw new IllegalStateException("Empty quote subscription");
    started = Instant.now();
    api.OnQuote.addListener((sender, q) -> accept(sender, q));
    api.SubscribeAll(points.keySet().toArray(String[]::new));
    jdbc.batchUpdate(
        """
        INSERT INTO native_feed_symbol(feed_id,symbol,generation,state) VALUES(?,?,?,?)
        ON DUPLICATE KEY UPDATE generation=VALUES(generation),state=VALUES(state)
        """,
        subscriptions);
  }

  private void accept(MT5API sender, Quote quote) {
    if (sender != client || overflow) return;
    var point = points.get(quote.Symbol);
    if (point == null || !(quote.Bid > 0 && quote.Ask >= quote.Bid && Double.isFinite(quote.Ask)))
      return;
    Instant broker = quote.Time.toInstant(zone), received = Instant.now();
    if (broker.isAfter(received.plusSeconds(5)) || broker.isBefore(received.minusSeconds(60)))
      return;
    if (!queue.offer(
        new Tick(
            sequence.incrementAndGet(),
            quote.Symbol,
            received,
            broker,
            quote.Bid,
            quote.Ask,
            point,
            currencies.get(quote.Symbol)))) overflow = true;
  }

  static Instant sessionStart(SymbolSessions sessions, Instant now, ZoneId zone) {
    if (sessions == null || sessions.Quotes == null || sessions.Quotes.size() != 7) return null;
    var today = now.atZone(zone).toLocalDate();
    for (var day : List.of(today, today.minusDays(1))) {
      for (var period : sessions.Quotes.get(day.getDayOfWeek().getValue() % 7)) {
        int start = period.StartTime, end = period.EndTime;
        if (start < 0 || start >= 1440 || end < 0 || end > 1440 || start == end) continue;
        var from = day.atStartOfDay().plusMinutes(start).atZone(zone).toInstant();
        var until =
            day.atStartOfDay()
                .plusMinutes(end <= start ? end + 1440 : end)
                .atZone(zone)
                .toInstant();
        if (!now.isBefore(from) && now.isBefore(until)) return from;
      }
    }
    return null;
  }

  @PreDestroy
  public synchronized void shutdown() {
    disconnect();
    if (configuration != null)
      jdbc.update(
          "UPDATE native_quote_feed SET owner='',state='DISCONNECTED' WHERE id=? AND owner=?",
          feedId,
          owner);
  }

  @Scheduled(fixedDelay = 60000)
  public void expireTicks() {
    if (client != null && feedId == 1)
      jdbc.update(
          "DELETE FROM native_quote_tick WHERE received_ms<? ORDER BY received_ms LIMIT 50000",
          System.currentTimeMillis() - Duration.ofHours(25).toMillis());
  }

  private synchronized void disconnect() {
    var api = client;
    client = null;
    if (api != null)
      try {
        api.Disconnect();
      } catch (RuntimeException ignored) {
      }
    points.clear();
    currencies.clear();
    queue.clear();
    latest.clear();
    overflow = false;
  }
}
