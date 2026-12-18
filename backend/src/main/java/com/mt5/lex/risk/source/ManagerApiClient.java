package com.mt5.lex.risk.source;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.*;
import java.nio.ByteBuffer;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.CompletionStage;
import java.util.concurrent.Flow;
import org.springframework.stereotype.Component;

@Component
public class ManagerApiClient {
  static final int MAX_RESPONSE_BYTES = 16 * 1024 * 1024;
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
          || uri.getHost() == null || uri.getUserInfo() != null || uri.getPort() == 0 || uri.getPort() > 65535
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
    String address = data.path("server_address").asText("");
    if (!data.path("server_name").isTextual() || name.isBlank() || name.length() > 120 || address.length() > 255)
      throw new IllegalStateException("Manager server name is unavailable");
    return new Identity(name, address);
  }

  public JsonNode get(String endpoint, String token, String path) {
    try {
      var request = HttpRequest.newBuilder(URI.create(endpoint(endpoint) + path))
          .timeout(Duration.ofSeconds(30)).header("User-Agent", "LEX-Risk/1.0")
          .header("Accept", "application/json").header("Cache-Control", "no-cache");
      if (token != null && !token.isBlank()) request.header("X-Internal-Token", token);
      var response = http.send(request.GET().build(), info -> new LimitedBody(MAX_RESPONSE_BYTES));
      if (response.statusCode() != 200)
        throw new IllegalStateException("Manager HTTP response unavailable");
      JsonNode body = mapper.readTree(response.body());
      if (!body.path("ret_code").isIntegralNumber() || body.path("ret_code").bigIntegerValue().signum() != 0)
        throw new IllegalStateException("Manager query failed");
      return body;
    } catch (InterruptedException interrupted) {
      Thread.currentThread().interrupt();
      throw new IllegalStateException("Manager query interrupted", interrupted);
    } catch (java.io.IOException | tools.jackson.core.JacksonException failure) {
      throw new IllegalStateException("Manager connection unavailable", failure);
    }
  }

  // Accumulate at most the allowed number of bytes even if no Content-Length was sent.
  static final class LimitedBody implements HttpResponse.BodySubscriber<byte[]> {
    private final HttpResponse.BodySubscriber<byte[]> delegate = HttpResponse.BodySubscribers.ofByteArray();
    private Flow.Subscription subscription;
    private long remaining;

    LimitedBody(long limit) { remaining = limit; }

    public CompletionStage<byte[]> getBody() { return delegate.getBody(); }
    public void onSubscribe(Flow.Subscription value) {
      subscription = value;
      delegate.onSubscribe(value);
    }
    public void onNext(List<ByteBuffer> buffers) {
      for (var buffer : buffers) {
        remaining -= buffer.remaining();
        if (remaining < 0) {
          subscription.cancel();
          delegate.onError(new java.io.IOException("Manager response exceeds size limit"));
          return;
        }
      }
      delegate.onNext(buffers);
    }
    public void onError(Throwable error) { delegate.onError(error); }
    public void onComplete() { delegate.onComplete(); }
  }

  public java.util.concurrent.CompletableFuture<WebSocket> stream(
      String endpoint, String token, WebSocket.Listener listener) {
    String address = endpoint(endpoint).replaceFirst("^http", "ws")
        + "/api/v1/ws/events?event_types=order.add,order.update,order.delete,position.add,position.update,position.delete,deal.add";
    var builder = http.newWebSocketBuilder().connectTimeout(Duration.ofSeconds(10))
        .header("User-Agent", "LEX-Risk/1.0");
    if (token != null && !token.isBlank()) builder.header("X-Internal-Token", token);
    return builder.buildAsync(URI.create(address), listener);
  }
}
