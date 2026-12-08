package com.mt5.lex.risk.source;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import org.springframework.stereotype.Component;

@Component
public class ManagerApiClient {
  public record Identity(String serverName, String serverAddress) {}

  private final ObjectMapper mapper;
  private final HttpClient http =
      HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();

  public ManagerApiClient(ObjectMapper mapper) {
    this.mapper = mapper;
  }

  public static String endpoint(String value) {
    try {
      URI uri = URI.create(value == null ? "" : value.strip());
      if (!java.util.Set.of("http", "https").contains(uri.getScheme())
          || uri.getHost() == null || uri.getUserInfo() != null
          || uri.getRawQuery() != null || uri.getRawFragment() != null)
        throw new IllegalArgumentException("Invalid Manager API endpoint");
      return uri.toString().replaceAll("/+$", "");
    } catch (RuntimeException invalid) {
      throw new IllegalArgumentException("Invalid Manager API endpoint", invalid);
    }
  }

  public Identity identity(String endpoint, String token) {
    var data = get(endpoint, token, "/api/v1/monitoring/server-info").required("result");
    String name = data.path("server_name").asText("");
    if (name.isBlank() || name.length() > 120)
      throw new IllegalStateException("Manager server name is unavailable");
    return new Identity(name, data.path("server_address").asText(""));
  }

  public JsonNode get(String endpoint, String token, String path) {
    try {
      var request = HttpRequest.newBuilder(URI.create(endpoint(endpoint) + path))
          .timeout(Duration.ofSeconds(30)).header("User-Agent", "LEX-Risk/1.0")
          .header("Accept", "application/json").header("Cache-Control", "no-cache");
      if (token != null && !token.isBlank()) request.header("X-Internal-Token", token);
      var response = http.send(request.GET().build(), HttpResponse.BodyHandlers.ofString());
      if (response.statusCode() != 200 || response.body().length() > 16_777_216)
        throw new IllegalStateException("Manager HTTP response unavailable");
      JsonNode body = mapper.readTree(response.body());
      if (!body.path("ret_code").isNumber() || body.path("ret_code").asInt() != 0)
        throw new IllegalStateException("Manager query failed");
      return body;
    } catch (InterruptedException interrupted) {
      Thread.currentThread().interrupt();
      throw new IllegalStateException("Manager query interrupted", interrupted);
    } catch (java.io.IOException failure) {
      throw new IllegalStateException("Manager connection unavailable", failure);
    }
  }

  public java.util.concurrent.CompletableFuture<WebSocket> stream(
      String endpoint, String token, WebSocket.Listener listener) {
    String address = endpoint(endpoint).replaceFirst("^http", "ws")
        + "/api/v1/ws/events?event_types=order.add,order.update,order.delete,position.add,position.update,position.delete,deal.add";
    if (token != null && !token.isBlank())
      address += "&auth=" + java.net.URLEncoder.encode(token, java.nio.charset.StandardCharsets.UTF_8);
    return http.newWebSocketBuilder().connectTimeout(Duration.ofSeconds(10))
        .header("User-Agent", "LEX-Risk/1.0").buildAsync(URI.create(address), listener);
  }
}
