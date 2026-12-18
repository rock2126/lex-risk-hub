package com.mt5.lex.risk.rules;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

final class RuleValidator {
  static final Set<String> PRIORITIES = Set.of("low", "medium", "high", "critical");

  static void validate(ObjectNode rule, JsonNode schema, String platform) {
    require(rule.path("name").isString(), "Rule name must be text");
    String name = rule.path("name").asString().strip();
    require(!name.isEmpty() && name.length() <= 200, "Rule name must contain 1–200 characters");
    rule.put("name", name);
    require(rule.path("enabled").isBoolean(), "enabled must be boolean");
    require(PRIORITIES.contains(rule.path("priority").asString("")), "Unknown priority");
    require(rule.path("params").isObject(), "Rule parameters are required");
    require(
        !schema.path("slug").asText().equals("slippage-asymmetry") || platform.equals("MT5"),
        "This rule requires MT5");
    ObjectNode params = (ObjectNode) rule.get("params");
    Set<String> allowed = new HashSet<>();
    for (JsonNode field : schema.required("fields")) {
      String key = field.required("key").asText();
      allowed.add(key);
      if (!params.has(key)) params.set(key, field.get("default"));
      JsonNode value = params.path(key);
      if (value.isNull() || value.isMissingNode()) {
        require(
            !field.path("required").asBoolean()
                || field.path("default").isNull()
                    && Set.of("string", "stringList").contains(field.path("type").asText()),
            key + " is required");
        continue;
      }
      validateField(field, value);
    }
    params
        .propertyNames()
        .forEach(k -> require(allowed.contains(k), "Unknown parameter: " + k));
    for (String scope : List.of("scopeGroups", "scopeSymbols", "scopeLogins", "scopeCurrencies")) {
      var values = rule.path(scope);
      if (values.isMissingNode()) {
        rule.putArray(scope);
        continue;
      }
      require(values.isArray() && values.size() <= 2000, "Invalid " + scope);
      values.forEach(
          item ->
              require(
                  item.isTextual() && !item.asText().isBlank() && item.asText().length() <= 256,
                  "Invalid " + scope));
    }
    for (String key : List.of("reportIntervalSec", "maxRemindCount")) {
      JsonNode value = rule.path(key);
      require(
          value.isIntegralNumber() && value.canConvertToInt() && value.intValue() >= 0,
          "Invalid " + key);
    }
    require(rule.path("resetOnValueChange").isBoolean(), "Invalid resetOnValueChange");
    if (params.path("lotMax").asDouble() > 0)
      require(
          params.path("lotMax").decimalValue().compareTo(params.path("lotThreshold").decimalValue())
              >= 0,
          "Invalid lot range");
    if (params.has("pipsMin"))
      require(
          params.path("pipsMax").asDouble() >= params.path("pipsMin").asDouble(),
          "Invalid pip range");
    if (params.has("sessionStartHourUtc"))
      require(
          !params.get("sessionStartHourUtc").equals(params.get("sessionEndHourUtc")),
          "Session hours must differ");
    if (params.has("includeSl"))
      require(
          params.path("includeSl").asBoolean() || params.path("includeTp").asBoolean(),
          "Select SL or TP");
    if (params.has("stdevMultiple"))
      require(
          params.path("stdevMultiple").asDouble() > 0 || params.path("absUsdAbove").asDouble() > 0,
          "A P&L threshold is required");
    if (schema.path("slug").asText().equals("synthetic-arbitrage")) {
      var sets = params.path("symbolSets");
      require(sets.isArray() && !sets.isEmpty(), "Symbol sets required");
      for (var set : sets) {
        var symbols =
            Arrays.stream(set.asText().split("\\+", -1))
                .map(String::strip)
                .map(s -> s.toUpperCase(Locale.ROOT))
                .toList();
        require(
            symbols.size() >= Math.max(3, params.path("minSymbols").asInt())
                && new HashSet<>(symbols).size() == symbols.size()
                && symbols.stream()
                    .noneMatch(s -> s.isEmpty() || s.contains("*") || s.contains("?")),
            "Invalid symbol set");
      }
    }
  }

  private static void validateField(JsonNode field, JsonNode value) {
    String key = field.path("key").asText();
    String type = field.path("type").asText();
    switch (type) {
      case "int", "number" -> {
        require(
            value.isNumber() && (!type.equals("int") || value.isIntegralNumber()),
            "Invalid number: " + key);
        if (field.path("min").isNumber())
          require(
              value.decimalValue().compareTo(field.get("min").decimalValue()) >= 0,
              key + " below minimum");
        if (field.path("max").isNumber())
          require(
              value.decimalValue().compareTo(field.get("max").decimalValue()) <= 0,
              key + " above maximum");
      }
      case "bool" -> require(value.isBoolean(), "Invalid flag: " + key);
      case "string" ->
          require(value.isTextual() && value.asText().length() <= 8192, "Invalid text: " + key);
      case "enum" -> require(option(field, value), "Invalid option: " + key);
      case "enumMulti", "stringList" -> {
        require(value.isArray() && value.size() <= 2000, "Invalid list: " + key);
        if (type.equals("enumMulti") && field.path("required").asBoolean())
          require(!value.isEmpty(), key + " is required");
        for (JsonNode item : value)
          require(
              type.equals("enumMulti")
                  ? option(field, item)
                  : item.isTextual() && item.asText().length() <= 256,
              "Invalid item: " + key);
      }
      default -> throw new IllegalStateException("Unsupported schema field " + type);
    }
  }

  private static boolean option(JsonNode field, JsonNode value) {
    for (JsonNode option : field.path("options"))
      if (option.path("value").equals(value)) return true;
    return false;
  }

  static void require(boolean condition, String message) {
    if (!condition) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
  }
}
