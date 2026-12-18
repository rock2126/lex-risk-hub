package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import tools.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;

class ManagerApiClientTest {
  @Test
  void readsActualIdentityAndRejectsBusinessErrorsAndBlankNames() throws Exception {
    var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
    var response = new java.util.concurrent.atomic.AtomicReference<>(
        "{\"ret_code\":0,\"result\":{\"server_name\":\"Actual-Live\",\"server_address\":\"192.0.2.1:443\"}}");
    server.createContext("/api/v1/monitoring/server-info", exchange -> {
      assertEquals("LEX-Risk/1.0", exchange.getRequestHeaders().getFirst("User-Agent"));
      assertEquals("test-token", exchange.getRequestHeaders().getFirst("X-Internal-Token"));
      byte[] body = response.get().getBytes(StandardCharsets.UTF_8);
      exchange.sendResponseHeaders(200, body.length);
      try (var output = exchange.getResponseBody()) { output.write(body); }
    });
    server.start();
    try {
      var client = new ManagerApiClient(new ObjectMapper());
      String endpoint = "http://127.0.0.1:" + server.getAddress().getPort();
      assertEquals("Actual-Live", client.identity(endpoint, "test-token").serverName());
      response.set("{\"ret_code\":9,\"result\":{\"server_name\":\"Fake\"}}");
      assertThrows(IllegalStateException.class, () -> client.identity(endpoint, "test-token"));
      for (String code : new String[]{"0.1", "4294967296", "\"0\""}) {
        response.set("{\"ret_code\":" + code + ",\"result\":{\"server_name\":\"Fake\"}}");
        assertThrows(IllegalStateException.class, () -> client.identity(endpoint, "test-token"));
      }
      response.set("{\"ret_code\":0,\"result\":{\"server_name\":null}}");
      assertThrows(IllegalStateException.class, () -> client.identity(endpoint, "test-token"));
    } finally {
      server.stop(0);
    }
  }

  @Test
  void stopsReadingOversizedChunkedResponses() {
    var body = new ManagerApiClient.LimitedBody(4);
    var subscription = mock(java.util.concurrent.Flow.Subscription.class);
    body.onSubscribe(subscription);
    body.onNext(java.util.List.of(java.nio.ByteBuffer.wrap(new byte[3])));
    body.onNext(java.util.List.of(java.nio.ByteBuffer.wrap(new byte[2])));
    verify(subscription).cancel();
    assertTrue(body.getBody().toCompletableFuture().isCompletedExceptionally());
  }

  @Test
  void webSocketHandshakeUsesHeaderAndKeepsSecretsOutOfUrls() throws Exception {
    var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
    var token = new java.util.concurrent.atomic.AtomicReference<String>();
    var url = new java.util.concurrent.atomic.AtomicReference<String>();
    server.createContext("/api/v1/ws/events", exchange -> {
      token.set(exchange.getRequestHeaders().getFirst("X-Internal-Token"));
      url.set(exchange.getRequestURI().toString());
      exchange.sendResponseHeaders(403, -1);
      exchange.close();
    });
    server.start();
    try {
      var client = new ManagerApiClient(new ObjectMapper());
      var attempt = client.stream("http://127.0.0.1:" + server.getAddress().getPort(),
          "test-token", new java.net.http.WebSocket.Listener() {});
      assertThrows(java.util.concurrent.ExecutionException.class,
          () -> attempt.get(10, java.util.concurrent.TimeUnit.SECONDS));
      assertEquals("test-token", token.get());
      assertFalse(url.get().contains("auth="));
      assertFalse(url.get().contains("test-token"));
    } finally {
      server.stop(0);
    }
  }

  @Test
  void connectionEndpointCannotHideCredentialsOrQueryTokens() {
    assertEquals("https://api.example.test", ManagerApiClient.endpoint("https://api.example.test/"));
    for (String value : new String[] {"file:///tmp/test", "https://user:secret@example.test",
        "https://example.test?token=secret", "https://example.test#fragment"})
      assertThrows(IllegalArgumentException.class, () -> ManagerApiClient.endpoint(value));
  }

  @Test
  void oversizedStreamFrameDoesNotPreventTheNextConnectionFromRecovering() {
    var jdbc = mock(org.springframework.jdbc.core.JdbcTemplate.class);
    var config = new ManagerApiAdapter.Config(1001, "https://example.test", null,
        "Broker", java.time.ZoneOffset.UTC, 1);
    when(jdbc.query(anyString(), org.mockito.ArgumentMatchers.<org.springframework.jdbc.core.RowMapper<ManagerApiAdapter.Config>>any()))
        .thenReturn(java.util.List.of(config));
    var client = mock(ManagerApiClient.class);
    var scheduler = mock(org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler.class);
    var poll = new java.util.concurrent.atomic.AtomicReference<Runnable>();
    var listener = new java.util.concurrent.atomic.AtomicReference<java.net.http.WebSocket.Listener>();
    var socket = mock(java.net.http.WebSocket.class);
    var handshake = new java.util.concurrent.CompletableFuture<java.net.http.WebSocket>();
    var task = mock(java.util.concurrent.ScheduledFuture.class);
    when(scheduler.scheduleWithFixedDelay(any(Runnable.class), any(java.time.Duration.class)))
        .thenAnswer(call -> { poll.set(call.getArgument(0)); return task; });
    when(client.stream(anyString(), isNull(), any(java.net.http.WebSocket.Listener.class)))
        .thenAnswer(call -> { listener.set(call.getArgument(2)); return handshake; });
    var sources = new ManagerApiSources(jdbc, mock(com.mt5.lex.risk.admin.SecretCipher.class),
        client, new ObjectMapper(), mock(SourcePolling.class), scheduler);
    sources.reconcile();
    poll.get().run();
    listener.get().onOpen(socket);
    listener.get().onText(socket, "x".repeat(1_048_577), true);
    handshake.complete(socket);
    listener.get().onText(socket, "{\"type\":\"welcome\"}", true);
    assertEquals("DISCONNECTED", sources.streamState(1001));
    var recovered = mock(java.net.http.WebSocket.class);
    listener.get().onOpen(recovered);
    listener.get().onText(recovered, "{\"type\":\"welcome\"}", true);
    assertEquals("STREAMING", sources.streamState(1001));
    sources.close();
  }
}
