package com.mt5.lex.risk.engine;

import tools.jackson.databind.JsonNode;
import java.time.*;
import java.util.*;
import java.util.function.*;
import java.util.stream.Collectors;

/** Chronological source facts and current inventory at one evaluation time. */
record RuleWindow(
    JsonNode config, List<MarketEvent> history, Supplier<List<MarketEvent>> inventoryLoader,
    MarketEvent event) {
  RuleWindow(JsonNode config, List<MarketEvent> history, List<MarketEvent> inventory, MarketEvent event) {
    this(config, history, () -> inventory, event);
  }

  List<MarketEvent> inventory() {
    return inventoryLoader.get();
  }

  record Hit(String dimension, double value, MarketEvent evidence, String reason) {}

  JsonNode params() {
    return config.required("params");
  }

  double threshold(String key) {
    return params().path(key).asDouble(Double.NaN);
  }

  String option(String key) {
    return params().path(key).asText("");
  }

  boolean flag(String key) {
    return params().path(key).asBoolean();
  }

  List<MarketEvent> scopedHistory() {
    return history.stream().filter(e -> RuleScope.matches(config, e, false)).toList();
  }

  List<MarketEvent> positions() {
    return inventory().stream()
        .filter(e -> e.kind().equals("position") && RuleScope.matches(config, e, false))
        .toList();
  }

  List<MarketEvent> accounts() {
    return inventory().stream()
        .filter(e -> e.kind().equals("account") && RuleScope.matches(config, e, true))
        .toList();
  }

  List<MarketEvent> recent(List<MarketEvent> rows, double seconds) {
    var start = event.time().minusMillis((long) (seconds * 1000));
    return rows.stream()
        .filter(e -> !e.time().isBefore(start) && !e.time().isAfter(event.time()))
        .toList();
  }

  static List<MarketEvent> select(List<MarketEvent> rows, Predicate<MarketEvent> predicate) {
    return rows.stream().filter(predicate).toList();
  }

  static double sum(List<MarketEvent> rows, ToDoubleFunction<MarketEvent> fn) {
    return rows.stream().mapToDouble(fn).sum();
  }

  static double mean(List<MarketEvent> rows, ToDoubleFunction<MarketEvent> fn) {
    return rows.stream().mapToDouble(fn).average().orElse(Double.NaN);
  }

  static Map<String, List<MarketEvent>> group(
      List<MarketEvent> rows, Function<MarketEvent, String> key) {
    return rows.stream()
        .collect(Collectors.groupingBy(key, LinkedHashMap::new, Collectors.toList()));
  }

  static double deviation(double[] numbers) {
    if (numbers.length < 2) return Double.NaN;
    double mean = Arrays.stream(numbers).average().orElseThrow();
    return Math.sqrt(
        Arrays.stream(numbers).map(n -> (n - mean) * (n - mean)).sum() / (numbers.length - 1));
  }

  static boolean inSession(Instant at, int start, int end) {
    int hour = at.atZone(ZoneOffset.UTC).getHour();
    return start < end ? hour >= start && hour < end : hour >= start || hour < end;
  }

  static LocalDate sessionDate(Instant at, int start, int end) {
    var utc = at.atZone(ZoneOffset.UTC);
    return start >= end && utc.getHour() < end ? utc.toLocalDate().minusDays(1) : utc.toLocalDate();
  }

  static List<String> tokens(String text) {
    return Arrays.stream(text.split("[,，;\\s]+")).filter(s -> !s.isBlank()).toList();
  }

  static void hit(List<Hit> out, String dimension, double value, MarketEvent event, String reason) {
    if (!Double.isNaN(value)) out.add(new Hit(dimension, value, event, reason));
  }
}
