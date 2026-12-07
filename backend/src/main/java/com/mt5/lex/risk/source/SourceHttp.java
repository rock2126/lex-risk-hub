package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.*;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import org.springframework.stereotype.Component;

@Component
public class SourceHttp {
  private final HttpClient client =
      HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
  private final ObjectMapper mapper;

  public SourceHttp(ObjectMapper mapper) {
    this.mapper = mapper;
  }

  public JsonNode read(String origin, String path, String token, JsonNode body) {
    URI url = URI.create(origin.replaceFirst("/+$", "") + path);
    var builder =
        HttpRequest.newBuilder(url)
            .timeout(Duration.ofSeconds(15))
            .header("Accept", "application/json");
    if (!token.isBlank()) builder.header("Authorization", "Bearer " + token);
    if (body == null) builder.GET();
    else
      builder
          .header("Content-Type", "application/json")
          .POST(HttpRequest.BodyPublishers.ofString(body.toString()));
    try {
      var response = client.send(builder.build(), HttpResponse.BodyHandlers.ofInputStream());
      try (var stream = response.body()) {
        if (response.statusCode() / 100 != 2)
          throw new IllegalStateException("Source returned HTTP " + response.statusCode());
        var data = mapper.readTree(stream);
        if (data == null) throw new IllegalStateException("Source returned an empty response");
        return data;
      }
    } catch (InterruptedException e) {
      Thread.currentThread().interrupt();
      throw new IllegalStateException("Source read interrupted", e);
    } catch (java.io.IOException e) {
      throw new IllegalStateException("Source read failed", e);
    }
  }
}
