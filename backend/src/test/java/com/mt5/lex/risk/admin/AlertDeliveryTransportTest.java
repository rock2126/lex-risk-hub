package com.mt5.lex.risk.admin;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.databind.*;
import com.mt5.lex.risk.admin.AlertDeliveryTransport.Delivery;
import com.mt5.lex.risk.admin.AlertDeliveryTransport.Destination;
import java.io.*;
import java.net.http.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Flow;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class AlertDeliveryTransportTest {
  @ParameterizedTest
  @CsvSource({
    "telegram,/text",
    "lark,/content/text",
    "teams,/attachments/0/content/body/0/text",
    "slack,/text",
    "http,/summary"
  })
  void forwardsOnlyTheChannelPayload(String channel, String textField) throws Exception {
    var mapper = new ObjectMapper();
    var http = mock(HttpClient.class);
    @SuppressWarnings("unchecked")
    HttpResponse<InputStream> response = mock(HttpResponse.class);
    when(response.statusCode()).thenReturn(200);
    when(response.body())
        .thenAnswer(
            i ->
                new ByteArrayInputStream(
                    "{\"ok\":true,\"code\":0}".getBytes(StandardCharsets.UTF_8)));
    when(http.send(
            any(), org.mockito.ArgumentMatchers.<HttpResponse.BodyHandler<InputStream>>any()))
        .thenReturn(response);
    var transport = new AlertDeliveryTransport(mapper, null, null, http);
    var alert = new Delivery(147, channel, "DEMO", 1, "test fill", "high", "2026-12-01T12:00:00Z");
    var target =
        new Destination(null, null, null, "12345", "https://receiver.invalid/hook", "123:local");
    transport.send(alert, target);
    var request = org.mockito.ArgumentCaptor.forClass(HttpRequest.class);
    verify(http).send(request.capture(), any());
    var sent = request.getValue();
    assertEquals("POST", sent.method());
    assertEquals("DEMO-147-" + channel, sent.headers().firstValue("Idempotency-Key").orElseThrow());
    assertEquals(
        channel.equals("telegram") ? "api.telegram.org" : "receiver.invalid", sent.uri().getHost());
    assertEquals(channel.equals("http"), sent.headers().firstValue("Authorization").isPresent());
    var raw = new ByteArrayOutputStream();
    sent.bodyPublisher()
        .orElseThrow()
        .subscribe(
            new Flow.Subscriber<ByteBuffer>() {
              public void onSubscribe(Flow.Subscription subscription) {
                subscription.request(Long.MAX_VALUE);
              }

              public void onNext(ByteBuffer buffer) {
                byte[] bytes = new byte[buffer.remaining()];
                buffer.get(bytes);
                raw.writeBytes(bytes);
              }

              public void onError(Throwable failure) {
                throw new AssertionError(failure);
              }

              public void onComplete() {}
            });
    var body = mapper.readTree(raw.toByteArray());
    assertTrue(body.at(textField).asText().contains(alert.summary()));
    assertFalse(body.toString().contains("123:local"));
    if (channel.equals("telegram"))
      assertEquals(target.recipient(), body.required("chat_id").asText());
    if (channel.equals("http")) assertEquals(147, body.required("alertId").asInt());
  }
}
