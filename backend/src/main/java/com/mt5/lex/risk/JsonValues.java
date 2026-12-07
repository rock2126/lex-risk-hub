package com.mt5.lex.risk;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;

@Component
public class JsonValues {
  private final ObjectMapper mapper;

  public JsonValues(ObjectMapper mapper) {
    this.mapper = mapper;
  }

  public JsonNode parse(String value) {
    try {
      return mapper.readTree(value);
    } catch (JsonProcessingException ex) {
      throw new IllegalStateException("Invalid stored JSON", ex);
    }
  }

  public static String text(JsonNode row, String... keys) {
    for (String key : keys) {
      JsonNode value = row.get(key);
      if (value != null && value.isValueNode() && !value.isNull()) {
        return value.asText();
      }
    }
    return null;
  }
}
