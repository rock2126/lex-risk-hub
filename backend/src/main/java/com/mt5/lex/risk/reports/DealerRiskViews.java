package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.DataMode;
import java.io.IOException;
import java.util.zip.GZIPInputStream;
import org.springframework.core.io.ClassPathResource;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/reports")
public class DealerRiskViews {
  private final DataMode mode;
  private final JsonNode cores;
  private final JsonNode symbols;
  private final JsonNode history;
  private final JsonNode reports;
  private final JsonNode bookTurnover;

  public DealerRiskViews(DataMode mode, ObjectMapper mapper) throws IOException {
    this.mode = mode;
    bookTurnover = load(mapper, "demo-book-turnover");
    reports = load(mapper, "demo-dealer-reports");
    history = load(mapper, "demo-symbol-history");
    cores = load(mapper, "demo-nop-cores");
    symbols = load(mapper, "demo-symbol-risk");
  }

  private static JsonNode load(ObjectMapper mapper, String name) throws IOException {
    try (var in = new GZIPInputStream(new ClassPathResource(name + ".json.gz").getInputStream())) {
      return mapper.readTree(in);
    }
  }

  @GetMapping("/hub-risk/book-turnover")
  public JsonNode bookTurnover(@RequestParam String scope) {
    mode.require("DEMO");
    return bookTurnover.has(scope)
        ? bookTurnover.get(scope)
        : com.fasterxml.jackson.databind.node.JsonNodeFactory.instance.arrayNode();
  }

  @GetMapping("/hub-nop/core-views")
  public JsonNode cores() {
    mode.require("DEMO");
    return cores;
  }

  @GetMapping("/hub-symrisk/dealer-scopes")
  public JsonNode scopes() {
    mode.require("DEMO");
    return symbols;
  }

  @GetMapping("/hub-symrisk/dealer-history")
  public Object history(@RequestParam(defaultValue = "") String server) {
    mode.require("DEMO");
    return java.util.Map.of(
        "books", history.path(server + "||"), "servers", history.path("servers"));
  }

  @GetMapping("/dealer-capture")
  public JsonNode report(
      @RequestParam String name,
      @RequestParam(defaultValue = "") String from,
      @RequestParam(defaultValue = "") String to) {
    mode.require("DEMO");
    var fields = reports.fields();
    while (fields.hasNext()) {
      var field = fields.next();
      String key = field.getKey();
      if (key.startsWith(name + "?")
          && (from.isEmpty() || key.equals(name + "?from=" + from + "&to=" + to)))
        return field.getValue();
    }
    return com.fasterxml.jackson.databind.node.NullNode.getInstance();
  }
}
