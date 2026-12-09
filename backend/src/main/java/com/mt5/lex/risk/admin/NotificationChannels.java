package com.mt5.lex.risk.admin;

import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import jakarta.mail.internet.InternetAddress;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.net.URI;
import java.security.Principal;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/channels")
public class NotificationChannels {
  public record Config(
      String channel,
      boolean enabled,
      Long smtpId,
      String sender,
      String senderName,
      String recipient,
      boolean hasDestination,
      boolean hasCredential,
      long revision) {}

  public record Edit(
      boolean enabled,
      Long smtpId,
      @Size(max = 254) String sender,
      @Size(max = 150) String senderName,
      @Size(max = 254) String recipient,
      @Size(max = 4000) String destination,
      @Size(max = 1500) String credential,
      boolean clearDestination,
      boolean clearCredential,
      long revision) {}

  private static final Set<String> CHANNELS =
      Set.of("email", "telegram", "teams", "slack", "lark", "http");
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final SecretCipher secrets;
  private final AuditLog audit;

  public NotificationChannels(
      JdbcTemplate jdbc, DataMode mode, SecretCipher secrets, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.secrets = secrets;
    this.audit = audit;
  }

  @GetMapping
  public List<Config> list() {
    return jdbc.query(
        "SELECT * FROM alert_channel WHERE data_mode=? ORDER BY channel",
        (r, i) ->
            new Config(
                r.getString("channel"),
                r.getBoolean("enabled"),
                r.getObject("smtp_id", Long.class),
                r.getString("sender"),
                r.getString("sender_name"),
                r.getString("recipient"),
                r.getString("destination") != null,
                r.getString("credential") != null,
                r.getLong("revision")),
        mode.name());
  }

  @PutMapping("/{channel}")
  @Transactional
  public void save(@PathVariable String channel, @Valid @RequestBody Edit edit, Principal actor) {
    if (!CHANNELS.contains(channel)) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
    var old =
        jdbc.queryForMap(
            "SELECT * FROM alert_channel WHERE channel=? AND data_mode=? FOR UPDATE",
            channel,
            mode.name());
    if (((Number) old.get("revision")).longValue() != edit.revision())
      throw new ResponseStatusException(HttpStatus.CONFLICT);
    String context = mode.name() + "/" + channel;
    String dest =
        secret(
            edit.destination(),
            edit.clearDestination(),
            (String) old.get("destination"),
            context + "/url");
    String credential =
        secret(
            edit.credential(),
            edit.clearCredential(),
            (String) old.get("credential"),
            context + "/token");
    boolean webhook = !channel.equals("email") && !channel.equals("telegram");
    if (webhook && provided(edit.destination())) validateEndpoint(edit.destination());
    if (channel.equals("http")
        && provided(edit.destination())
        && old.get("credential") != null
        && !provided(edit.credential())
        && !edit.clearCredential())
      throw bad("Enter or clear the token when changing the endpoint");
    Long smtp = channel.equals("email") ? edit.smtpId() : null;
    if (smtp != null
        && jdbc.queryForObject(
                "SELECT COUNT(*) FROM smtp_service WHERE data_mode=? AND id=?",
                Integer.class,
                mode.name(),
                smtp)
            == 0) throw bad("Unknown SMTP service");
    if (edit.enabled()) {
      if (webhook && dest == null) throw bad("Endpoint required");
      if (channel.equals("telegram") && (!provided(edit.recipient()) || credential == null))
        throw bad("Chat and bot token required");
      if (channel.equals("email")) {
        address(edit.sender());
        address(edit.recipient());
        if (smtp == null
            || jdbc.queryForObject(
                    "SELECT COUNT(*) FROM smtp_service WHERE id=? AND data_mode=? AND"
                        + " JSON_CONTAINS(verified_senders,JSON_QUOTE(?))",
                    Integer.class,
                    smtp,
                    mode.name(),
                    edit.sender())
                != 1) throw bad("Choose a permitted SMTP sender");
      }
    }
    if (provided(edit.senderName()) && edit.senderName().chars().anyMatch(Character::isISOControl))
      throw bad("Invalid sender name");
    if (channel.equals("telegram")
        && provided(edit.credential())
        && !edit.credential().matches("[0-9]+:[a-zA-Z0-9_-]+")) throw bad("Invalid bot token");
    RuleController.checkRevision(
        jdbc.update(
            """
UPDATE alert_channel SET enabled=?,smtp_id=?,sender=?,sender_name=?,recipient=?,destination=?,credential=?,revision=revision+1
WHERE channel=? AND data_mode=? AND revision=?
""",
            edit.enabled(),
            smtp,
            edit.sender(),
            edit.senderName(),
            edit.recipient(),
            webhook ? dest : null,
            Set.of("http", "telegram").contains(channel) ? credential : null,
            channel,
            mode.name(),
            edit.revision()));
    jdbc.update(
        "UPDATE alert_delivery SET state='cancelled' WHERE data_mode=? AND channel=? AND"
            + " state='pending'",
        mode.name(),
        channel);
    audit.record(
        actor.getName(),
        "channel.update." + channel,
        0L,
        "渠道=" + channel + "，状态=" + (edit.enabled() ? "启用" : "停用"));
  }

  @GetMapping("/deliveries")
  public List<Map<String, Object>> deliveries() {
    return jdbc.queryForList(
        "SELECT alert_id AS alertId,channel,state,attempts,updated_at AS updatedAt FROM"
            + " alert_delivery WHERE data_mode=? ORDER BY updated_at DESC,alert_id DESC LIMIT 100",
        mode.name());
  }

  private String secret(String value, boolean clear, String old, String purpose) {
    if (clear && provided(value)) throw bad("Cannot replace and clear the same value");
    return clear ? null : provided(value) ? secrets.encrypt(value.strip(), purpose) : old;
  }

  private static boolean provided(String value) {
    return value != null && !value.isBlank();
  }

  private static void address(String value) {
    try {
      if (!provided(value)) throw bad("Email address required");
      var email = new InternetAddress(value, true);
      email.validate();
      if (!email.getAddress().equals(value) || value.chars().anyMatch(Character::isISOControl))
        throw bad("Invalid email address");
    } catch (jakarta.mail.internet.AddressException e) {
      throw bad("Invalid email address");
    }
  }

  private static void validateEndpoint(String value) {
    try {
      URI uri = URI.create(value);
      if (!"https".equalsIgnoreCase(uri.getScheme())
          || uri.getHost() == null
          || uri.getUserInfo() != null
          || uri.getFragment() != null) throw bad("HTTPS webhook URL required");
    } catch (IllegalArgumentException e) {
      throw bad("Invalid webhook URL");
    }
  }

  private static ResponseStatusException bad(String msg) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, msg);
  }
}
