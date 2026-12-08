package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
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
      response.set("{\"ret_code\":0,\"result\":{\"server_name\":null}}");
      assertThrows(IllegalStateException.class, () -> client.identity(endpoint, "test-token"));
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
}
