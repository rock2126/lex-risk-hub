package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.DataMode;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.*;
import java.util.zip.GZIPInputStream;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Full dealer lists and broker-day account/product facts from the same Demo capture. */
@RestController
@RequestMapping("/api/reports/hub-clients/periods")
public class ClientPeriods {
  private final DataMode mode;
  private final JsonNode captures;
  private final JsonNode facts;
  private final SortedSet<String> products = new TreeSet<>();
  private final SortedSet<String> dates = new TreeSet<>();
  private static final List<String> AMOUNTS =
      List.of("closedLots", "pnlUsd", "todayPnlUsd", "pnlA", "pnlB");

  public ClientPeriods(DataMode mode, ObjectMapper mapper) throws IOException {
    this.mode = mode;
    captures = load(mapper, "demo-client-periods");
    facts = load(mapper, "demo-client-facts");
    for (var row : facts) {
      products.add(row.path("symbol").asText());
      if (row.hasNonNull("day")) dates.add(row.get("day").asText());
    }
  }

  private static JsonNode load(ObjectMapper mapper, String name) throws IOException {
    try (var input =
        new GZIPInputStream(new ClassPathResource(name + ".json.gz").getInputStream())) {
      return mapper.readTree(input);
    }
  }

  @GetMapping
  public Map<String, Object> options() {
    mode.require("DEMO");
    return Map.of("from", dates.first(), "to", dates.last(), "symbols", products);
  }

  @GetMapping("/rows")
  public Object rows(
      @RequestParam LocalDate from,
      @RequestParam LocalDate to,
      @RequestParam(defaultValue = "") List<String> symbols) {
    mode.require("DEMO");
    var selected = new TreeSet<>(symbols);
    selected.remove("");
    if (!products.containsAll(selected)
        || from.isAfter(to)
        || from.toString().compareTo(dates.first()) < 0
        || to.toString().compareTo(dates.last()) > 0)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Outside captured report scope");
    if (selected.size() == products.size()) selected.clear();
    var exact = captures.get(from + "|" + to + "|" + String.join(",", selected));
    if (exact != null) return exact;
    var rows = new LinkedHashMap<List<String>, Map<String, Object>>();
    for (var fact : facts) {
      String day = fact.path("day").asText("");
      if (!selected.isEmpty() && !selected.contains(fact.path("symbol").asText())) continue;
      if (!day.isEmpty()
          && (day.compareTo(from.toString()) < 0 || day.compareTo(to.toString()) > 0)) continue;
      var key = List.of(fact.path("server").asText(), fact.path("login").asText());
      var row =
          rows.computeIfAbsent(
              key,
              unused -> {
                var result = new LinkedHashMap<String, Object>();
                for (String field : List.of("server", "login", "name", "country", "group"))
                  result.put(field, fact.path(field).asText());
                return result;
              });
      row.merge("trades", fact.path("trades").intValue(), (a, b) -> (int) a + (int) b);
      for (String field : AMOUNTS)
        row.merge(
            field, fact.path(field).decimalValue(), (a, b) -> ((BigDecimal) a).add((BigDecimal) b));
    }
    for (var row : rows.values())
      for (String field : AMOUNTS)
        row.computeIfPresent(field, (k, v) -> ((BigDecimal) v).setScale(2, RoundingMode.HALF_UP));
    return rows.values();
  }

  @GetMapping("/report-facts")
  public List<JsonNode> reportFacts(
      @RequestParam LocalDate from,
      @RequestParam LocalDate to,
      @RequestParam(defaultValue = "") String server,
      @RequestParam(defaultValue = "") List<String> groups,
      @RequestParam(defaultValue = "") String book,
      @RequestParam(defaultValue = "") List<String> symbols,
      @RequestParam(defaultValue = "") List<String> countries) {
    mode.require("DEMO");
    if (from.isAfter(to)
        || from.toString().compareTo(dates.first()) < 0
        || to.toString().compareTo(dates.last()) > 0)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Outside captured report scope");
    List<JsonNode> selected = new ArrayList<>();
    for (var f : facts) {
      String group = f.path("group").asText(), day = f.path("day").asText("");
      String suffix = group.substring(group.lastIndexOf((char) 92) + 1);
      String allocation =
          switch (suffix) {
            case "A" -> "a";
            case "H", "VIP" -> "hybrid";
            default -> "b";
          };
      if (!day.isEmpty()
          && (day.compareTo(from.toString()) < 0 || day.compareTo(to.toString()) > 0)) continue;
      if (!server.isBlank() && !server.equals(f.path("server").asText())
          || !groups.isEmpty() && !groups.contains(group)
          || !book.isBlank() && !book.equals(allocation)
          || !symbols.isEmpty() && !symbols.contains(f.path("symbol").asText())
          || !countries.isEmpty() && !countries.contains(f.path("country").asText())) continue;
      selected.add(f);
    }
    return selected;
  }
}
