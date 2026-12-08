package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.JsonValues;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.*;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
public class Mt5SqlAdapter implements SourceAdapter {
  private final Mt5SnapshotDatabase db;
  private final JdbcTemplate risk;
  private final ObjectMapper mapper;
  private final JsonValues json;
  private final Mt5SymbolDirectory symbols;

  public Mt5SqlAdapter(
      Mt5SnapshotDatabase db,
      JdbcTemplate risk,
      ObjectMapper mapper,
      JsonValues json,
      Mt5SymbolDirectory symbols) {
    this.db = db;
    this.symbols = symbols;
    this.risk = risk;
    this.mapper = mapper;
    this.json = json;
  }

  public long sourceId() {
    return 103;
  }

  public boolean configured() {
    return db.configured();
  }

  public Snapshot read(Instant through, Instant previous) {
    String stored =
        risk.queryForObject(
            "SELECT deal_cursor FROM risk_source WHERE id=?", String.class, sourceId());
    ObjectNode cursor =
        stored == null ? mapper.createObjectNode() : (ObjectNode) json.parse(stored);
    return db.read(conn -> load(conn, cursor, stored == null));
  }

  private Snapshot load(Connection conn, ObjectNode cursor, boolean first) throws SQLException {
    var events = new ArrayList<ObjectNode>();
    var items = new ArrayList<Item>();
    symbols.refresh(conn);
    Instant asOf = Instant.EPOCH;
    boolean hasMoreDeals = false;
    var tables = Mt5SnapshotDatabase.partitions(conn, "deals");
    if (tables.isEmpty()) throw new SQLException("Missing deal partitions");
    for (String table : tables) {
      var last =
          Mt5SnapshotDatabase.rows(
              conn, "SELECT Deal,TimeMsc FROM " + table + " ORDER BY Deal DESC LIMIT 1");
      if (last.isEmpty()) continue;
      var latest = last.get(0);
      asOf = max(asOf, instant(latest.get("TimeMsc")));
      if (first) {
        cursor.put(table, latest.get("Deal").toString());
        continue;
      }
      var rows =
          dealPage(
              conn,
              table,
              new BigDecimal(cursor.path(table).asText("0")),
              new BigDecimal(latest.get("Deal").toString()));
      for (var row : rows) {
        deal(row, events);
        cursor.put(table, row.get("ticket").toString());
      }
      hasMoreDeals |= !latest.get("Deal").toString().equals(cursor.path(table).asText());
    }
    // Consume the historical backlog in bounded transactions before projecting current inventory.
    if (hasMoreDeals) return new Snapshot(List.of(), events, cursor, asOf, true, false);
    var orders =
        Mt5SnapshotDatabase.rows(
            conn, Mt5Tables.ORDER + " WHERE t.Type BETWEEN 2 AND 7 AND t.VolumeCurrentExt>0");
    for (var row : orders) {
      String ticket = row.get("ticket").toString();
      Instant setup = instant(row.get("setupTime"));
      asOf = max(asOf, setup);
      var e =
          event(row, "pending", "pending:" + ticket, setup)
              .put("side", ((Number) row.get("orderType")).intValue() % 2 == 0 ? "buy" : "sell");
      e.set("priceOpen", e.get("priceOrder"));
      items.add(
          new Item(
              "pending", ticket, row.get("login").toString(), row.get("symbol").toString(), e));
    }
    var positions = Mt5SnapshotDatabase.rows(conn, Mt5Tables.POSITION);
    for (var row : positions) asOf = max(asOf, instant(row.get("updatedAt")));
    var prices = latestPrices(conn);
    for (var quote : prices.values()) asOf = max(asOf, instant(quote.get("Time")));
    Instant dayStart = asOf.atZone(db.zone()).toLocalDate().atStartOfDay(db.zone()).toInstant();
    cursor.put("_dayStart", dayStart.toString());
    Instant coverage = historyStart(conn, tables, asOf);
    if (coverage == null) cursor.remove("_historyFrom");
    else cursor.put("_historyFrom", coverage.toString());
    for (var row : accountRows(conn)) {
      var registration = row.remove("registration");
      String email = identity(row.remove("clientEmail"), true);
      String fallbackEmail = identity(row.remove("userEmail"), true);
      String document = identity(row.remove("clientDocument"), false);
      String fallbackDocument = identity(row.remove("userDocument"), false);
      var event = event(row, "account", "account:" + row.get("login"), asOf);
      putIdentity(event, "email", email.isEmpty() ? fallbackEmail : email);
      putIdentity(event, "idNumber", document.isEmpty() ? fallbackDocument : document);
      if (registration != null && !registration.toString().startsWith("0000-")) {
        // An ambiguous registration is unusable for dormancy, independently of the other rules.
        LocalDateTime wall = LocalDateTime.parse(registration.toString().replace(' ', 'T'));
        var offsets = db.zone().getRules().getValidOffsets(wall);
        if (offsets.size() == 1) event.put("createdAt", wall.toInstant(offsets.get(0)).toString());
      }
      items.add(
          new Item(
              "account", event.path("login").asText(), event.path("login").asText(), null, event));
    }
    for (var row : positions) {
      String id = row.get("positionId").toString(), login = row.get("login").toString();
      var event = event(row, "position", "position:" + id, instant(row.get("updatedAt")));
      event.put("openTimeUtc", instant(row.get("openTime")).toString());
      // After midnight the last pre-midnight tick is authoritative while it is still the
      // latest broker quote. Require an unchanged position, matching mark and direct USD P&L.
      var closing = prices.get(event.path("symbol").asText());
      if (closing != null
          && instant(closing.get("Time")).isBefore(dayStart)
          && instant(row.get("updatedAt")).isBefore(dayStart)
          && event.path("currency").asText().equals("USD")
          && event.path("quoteCurrency").asText().equals("USD")
          && event.path("profitRate").asDouble() == 1d) {
        String side = event.path("side").asText().equals("buy") ? "BidLast" : "AskLast";
        double mark = ((Number) closing.get(side)).doubleValue();
        if (mark > 0 && mark == event.path("priceCurrent").asDouble()) {
          event.put("openingQuoteUtc", instant(closing.get("Time")).toString());
        }
      }
      notional(event, "priceOpen");
      String currency = event.path("currency").asText(),
          quote = event.path("quoteCurrency").asText(),
          base = event.path("baseCurrency").asText();
      if (currency.equals("USD") && event.path("profitRate").asDouble() > 0) {
        var rates = event.putObject("exposureRates");
        rates.put(quote, event.path("profitRate").decimalValue());
        rates.put(
            base,
            event
                .path("priceCurrent")
                .decimalValue()
                .multiply(event.path("profitRate").decimalValue()));
      }
      items.add(
          new Item("position", login + ":" + id, login, event.path("symbol").asText(), event));
    }
    String digest = inventoryDigest(items);
    boolean changed = !digest.equals(cursor.path("_inventoryDigest").asText());
    cursor.put("_inventoryDigest", digest);
    return new Snapshot(items, events, cursor, asOf, false, changed);
  }

  private Map<String, Map<String, Object>> latestPrices(Connection conn) throws SQLException {
    var quotes = new HashMap<String, Map<String, Object>>();
    if (TradingDatabase.rows(
            conn,
            """
SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='mt5_prices'
""")
        .isEmpty()) return quotes;
    for (var row :
        TradingDatabase.rows(
            conn,
            """
            SELECT Symbol,Time,BidLast,AskLast FROM mt5_prices
            WHERE Time >= '1971-01-01' ORDER BY Time,Price_ID
            """))
      quotes.put(row.get("Symbol").toString(), row);
    return quotes;
  }

  // Keep contact fields out of the public accounts report and out of stored snapshot payloads.
  private static List<Map<String, Object>> accountRows(Connection conn) throws SQLException {
    var columns = new HashSet<String>();
    for (var row :
        Mt5SnapshotDatabase.rows(
            conn,
            """
            SELECT CONCAT(table_name,'.',LOWER(column_name)) col FROM information_schema.columns
            WHERE table_schema=DATABASE() AND table_name IN ('mt5_clients','mt5_users')
            """))
      columns.add(row.get("col").toString());
    boolean clients =
        columns.contains("mt5_clients.clientid") && columns.contains("mt5_users.clientid");
    String status = columns.contains("mt5_users.status") ? "NULLIF(TRIM(u.Status),'')" : "NULL";
    if (columns.contains("mt5_users.rights")) {
      // MT5 USER_RIGHT_ENABLED is bit zero. Other rights govern trading permissions.
      status =
          "CASE WHEN u.Rights IS NULL THEN "
              + status
              + " WHEN (u.Rights & 1)=1 THEN 'enabled' ELSE 'disabled' END";
    }
    String sql =
        "SELECT a.*,"
            + status
            + " AS status"
            + (columns.contains("mt5_users.name") ? ",u.Name name" : "")
            + (columns.contains("mt5_users.country") ? ",u.Country country" : "")
            + (columns.contains("mt5_users.registration") ? ",u.Registration registration" : "")
            + (columns.contains("mt5_users.email") ? ",u.Email userEmail" : "")
            + (columns.contains("mt5_users.id") ? ",u.ID userDocument" : "")
            + (clients && columns.contains("mt5_clients.contactemail")
                ? ",c.ContactEmail clientEmail"
                : "")
            + (clients && columns.contains("mt5_clients.persondocumentnumber")
                ? ",c.PersonDocumentNumber clientDocument"
                : "")
            + " FROM ("
            + Mt5Tables.ACCOUNT
            + ") a LEFT JOIN mt5_users u ON u.Login=CAST(a.login AS UNSIGNED)"
            + (clients ? " LEFT JOIN mt5_clients c ON u.ClientID>0 AND c.ClientID=u.ClientID" : "");
    return Mt5SnapshotDatabase.rows(conn, sql);
  }

  private static String identity(Object raw, boolean email) {
    if (raw == null) return "";
    String key = raw.toString().replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
    return key.contains("*") || email && !key.contains("@") ? "" : key;
  }

  private static void putIdentity(ObjectNode event, String field, String value) {
    if (value.isEmpty()) return;
    try {
      byte[] digest =
          MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
      event.put(field + "Hash", HexFormat.of().formatHex(digest));
      event.put(field + "Length", value.length());
    } catch (NoSuchAlgorithmException e) {
      throw new IllegalStateException(e);
    }
  }

  // A missing annual partition breaks the provable inactivity window.
  private Instant historyStart(Connection conn, List<String> tables, Instant asOf)
      throws SQLException {
    int year = asOf.atZone(db.zone()).getYear();
    if (!tables.contains("mt5_deals_" + year)) return null;
    int first = year;
    while (tables.contains("mt5_deals_" + (first - 1))) first--;
    for (int y = first; y <= year; y++) {
      Object start =
          Mt5SnapshotDatabase.rows(
                  conn,
                  "SELECT MIN(TimeMsc) earliest FROM mt5_deals_" + y + " WHERE Action IN (0,1)")
              .get(0)
              .get("earliest");
      if (start != null) return instant(start);
    }
    return null;
  }

  // A frozen upstream database must not cause a full rewrite of the same risk inventory on every
  // poll.
  private String inventoryDigest(List<Item> items) {
    try {
      var sha = java.security.MessageDigest.getInstance("SHA-256");
      items.stream()
          .sorted(Comparator.comparing(Item::kind).thenComparing(Item::key))
          .forEach(
              item -> {
                sha.update(
                    item.data().toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
                sha.update((byte) 0);
              });
      return HexFormat.of().formatHex(sha.digest());
    } catch (java.security.NoSuchAlgorithmException e) {
      throw new IllegalStateException(e);
    }
  }

  static List<Map<String, Object>> dealPage(
      Connection conn, String table, BigDecimal after, BigDecimal through) throws SQLException {
    if (!table.matches("mt5_deals_[0-9]{4}"))
      throw new IllegalArgumentException("Invalid MT5 deal partition");
    var available =
        Mt5SnapshotDatabase.rows(
            conn,
            "SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema=DATABASE() AND"
                + " table_name=? AND column_name IN ('MarketBid','MarketAsk')",
            table);
    boolean quoted = "2".equals(available.get(0).get("n").toString());
    String sql =
        "SELECT "
            + Mt5Tables.DEAL_FIELDS
            + (quoted ? ",t.MarketBid marketBid,t.MarketAsk marketAsk" : "")
            + ",t.ContractSize unitsPerLot,t.RateProfit profitRate,t.PricePosition"
            + " pricePosition,t.PriceSL priceSL,t.PriceTP priceTP,g.Currency currency,u.`Group`"
            + " groupName,s.Point point FROM "
            + table
            + " t"
            + Mt5Tables.GROUPS
            + " LEFT JOIN mt5_symbols s ON s.Symbol=t.Symbol WHERE t.Deal>? AND t.Deal<=? ORDER BY"
            + " t.Deal LIMIT 1000";
    return Mt5SnapshotDatabase.rows(conn, sql, after, through);
  }

  private ObjectNode event(Map<String, Object> row, String kind, String id, Instant at) {
    ObjectNode e = mapper.valueToTree(row);
    if (e.hasNonNull("groupName")) e.set("group", e.remove("groupName"));
    return e.put("kind", kind)
        .put("eventId", id)
        .put("timeUtc", at.toString())
        .put("tzOffsetMin", db.zone().getRules().getOffset(at).getTotalSeconds() / 60);
  }

  void deal(Map<String, Object> row, List<ObjectNode> out) {
    int action = ((Number) row.get("action")).intValue();
    Instant at = instant(row.get("dealTime"));
    String id = "deal:" + row.get("ticket");
    if (action > 1) {
      // Dealer actions for fees and dividends are not deposits or withdrawals.
      if (action == 2) {
        var e = event(row, "balance", id, at);
        e.set("amount", e.get("profit"));
        out.add(e);
      }
      return;
    }
    int entry = ((Number) row.get("entryType")).intValue();
    if (entry < 0 || entry > 3) throw new IllegalArgumentException("Unsupported MT5 deal entry");
    var e = event(row, entry == 0 ? "open" : "close", id, at);
    String side = action == 0 ? "buy" : "sell";
    e.put("executionSide", side).put("side", entry == 0 ? side : action == 0 ? "sell" : "buy");
    e.set(entry == 0 ? "priceOpen" : "priceClose", e.get("price"));
    if (entry != 0 && e.path("pricePosition").asDouble() > 0)
      e.set("priceOpen", e.get("pricePosition"));
    e.put(
        "reason",
        switch (e.path("reason").asInt()) {
          case 4 -> "SL";
          case 5 -> "TP";
          case 6 -> "StopOut";
          default -> e.path("reason").asText();
        });
    BigDecimal lots = e.path("lots").decimalValue();
    if (entry == 2) e.set("lots", e.get("closedLots"));
    if (e.path("lots").decimalValue().signum() > 0) {
      notional(e, "price");
      out.add(e);
    }
    if (entry == 2 && lots.compareTo(e.path("closedLots").decimalValue()) > 0) {
      var opening =
          e.deepCopy()
              .put("kind", "open")
              .put("eventId", id + ":in")
              .put("side", side)
              .put("lots", lots.subtract(e.path("closedLots").decimalValue()));
      opening.set("priceOpen", opening.get("price"));
      opening.remove(List.of("profit", "fee", "swap", "commission", "priceClose"));
      notional(opening, "price");
      out.add(opening);
    }
  }

  private static void notional(ObjectNode e, String price) {
    BigDecimal rate =
        switch (e.path("currency").asText()) {
          case "USD" -> BigDecimal.ONE;
          case "USC" -> new BigDecimal("0.01");
          default -> BigDecimal.ZERO;
        };
    if (rate.signum() > 0 && e.path("profitRate").asDouble() > 0)
      e.put(
          "notionalUsd",
          e.path("lots")
              .decimalValue()
              .multiply(e.path("unitsPerLot").decimalValue())
              .multiply(e.path(price).decimalValue())
              .multiply(e.path("profitRate").decimalValue())
              .multiply(rate)
              .abs());
  }

  private Instant instant(Object value) {
    LocalDateTime wall = LocalDateTime.parse(value.toString().replace(' ', 'T'));
    var offsets = db.zone().getRules().getValidOffsets(wall);
    if (offsets.size() != 1) throw new IllegalArgumentException("Ambiguous MT5 broker timestamp");
    return wall.toInstant(offsets.get(0));
  }

  private static Instant max(Instant a, Instant b) {
    return a.isAfter(b) ? a : b;
  }
}
