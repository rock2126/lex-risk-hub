package com.mt5.lex.risk.admin;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.mail.internet.InternetAddress;
import java.net.URI;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.stereotype.Component;

@Component
public class AlertDeliveryTransport {
  record Delivery(
      long id,
      String channel,
      String mode,
      long revision,
      String summary,
      String priority,
      String occurred) {}

  record Destination(
      Long smtpId, String sender, String senderName, String recipient, String url, String token) {}

  private final HttpClient http;
  private final ObjectMapper mapper;
  private final MailServices mail;
  private final JdbcTemplate jdbc;

  @org.springframework.beans.factory.annotation.Autowired
  public AlertDeliveryTransport(ObjectMapper mapper, MailServices mail, JdbcTemplate jdbc) {
    this(
        mapper,
        mail,
        jdbc,
        HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(5))
            .followRedirects(HttpClient.Redirect.NEVER)
            .build());
  }

  AlertDeliveryTransport(
      ObjectMapper mapper, MailServices mail, JdbcTemplate jdbc, HttpClient http) {
    this.http = http;
    this.mapper = mapper;
    this.mail = mail;
    this.jdbc = jdbc;
  }

  void send(Delivery alert, Destination dest) throws Exception {
    String title = "LEX " + alert.mode + " #" + alert.id + " [" + alert.priority + "]";
    String message = title + "\n" + alert.summary + "\n" + alert.occurred;
    if (alert.channel.equals("email")) {
      if (jdbc.queryForObject(
              "SELECT COUNT(*) FROM smtp_service WHERE id=? AND data_mode=? AND"
                  + " JSON_CONTAINS(verified_senders,JSON_QUOTE(?))",
              Integer.class,
              dest.smtpId,
              alert.mode,
              dest.sender)
          != 1) throw new IllegalStateException("Sender is no longer enabled");
      var sender = mail.senderFor(dest.smtpId, alert.mode);
      var mime = sender.createMimeMessage();
      var helper = new MimeMessageHelper(mime, StandardCharsets.UTF_8.name());
      helper.setFrom(
          new InternetAddress(dest.sender, dest.senderName, StandardCharsets.UTF_8.name()));
      helper.setTo(dest.recipient);
      helper.setSubject(title);
      helper.setText(message);
      sender.send(mime);
      return;
    }
    var payload =
        switch (alert.channel) {
          case "telegram" -> Map.of("chat_id", dest.recipient, "text", message);
          case "lark" -> Map.of("msg_type", "text", "content", Map.of("text", message));
          case "teams" ->
              Map.of(
                  "type",
                  "message",
                  "attachments",
                  java.util.List.of(
                      Map.of(
                          "contentType",
                          "application/vnd.microsoft.card.adaptive",
                          "content",
                          Map.of(
                              "type",
                              "AdaptiveCard",
                              "version",
                              "1.2",
                              "body",
                              java.util.List.of(
                                  Map.of("type", "TextBlock", "text", message, "wrap", true))))));
          case "slack" -> Map.of("text", message);
          case "http" ->
              Map.of(
                  "alertId",
                  alert.id,
                  "mode",
                  alert.mode,
                  "priority",
                  alert.priority,
                  "summary",
                  alert.summary,
                  "occurredAt",
                  alert.occurred);
          default -> throw new IllegalStateException("Unknown channel");
        };
    URI url =
        URI.create(
            alert.channel.equals("telegram")
                ? "https://api.telegram.org/bot" + dest.token + "/sendMessage"
                : dest.url);
    var request =
        HttpRequest.newBuilder(url)
            .timeout(Duration.ofSeconds(8))
            .header("Content-Type", "application/json")
            .header("Idempotency-Key", alert.mode + "-" + alert.id + "-" + alert.channel)
            .POST(HttpRequest.BodyPublishers.ofString(mapper.writeValueAsString(payload)));
    if (alert.channel.equals("http") && dest.token != null)
      request.header("Authorization", "Bearer " + dest.token);
    var response = http.send(request.build(), HttpResponse.BodyHandlers.ofInputStream());
    try (var body = response.body()) {
      if (response.statusCode() / 100 != 2)
        throw new IllegalStateException("Receiver rejected alert");
      if (alert.channel.equals("lark") || alert.channel.equals("telegram")) {
        JsonNode status = mapper.readTree(body.readNBytes(65536));
        if (status == null
            || (alert.channel.equals("telegram")
                ? !status.path("ok").asBoolean()
                : status.path("code").asInt(-1) != 0 && status.path("StatusCode").asInt(-1) != 0))
          throw new IllegalStateException("Receiver rejected alert");
      }
    }
  }
}
