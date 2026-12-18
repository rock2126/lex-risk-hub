package com.mt5.lex.risk.admin;

import tools.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.AuditLog;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.rules.RuleController;
import jakarta.mail.MessagingException;
import jakarta.mail.internet.InternetAddress;
import java.security.Principal;
import java.util.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mail.javamail.JavaMailSenderImpl;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/admin/mail-services")
public class MailServices {
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final SecretCipher secrets;
  private final ObjectMapper json;
  private final AuditLog audit;

  public MailServices(
      JdbcTemplate jdbc, DataMode mode, SecretCipher secrets, ObjectMapper json, AuditLog audit) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.secrets = secrets;
    this.json = json;
    this.audit = audit;
  }

  public record Change(
      String name,
      String host,
      int port,
      boolean useTls,
      String user,
      String password,
      boolean clearPassword,
      List<String> verifiedSenders,
      List<Long> assignedCompanyIds,
      long revision) {}

  public record Service(
      long id,
      String name,
      String host,
      int port,
      boolean useTls,
      String user,
      boolean hasPassword,
      List<String> verifiedSenders,
      List<Long> assignedCompanyIds,
      long revision) {}

  @GetMapping
  @Transactional(readOnly = true)
  public List<Service> list() {
    Map<Long, List<Long>> companies = new HashMap<>();
    jdbc.query(
        "SELECT c.service_id,c.company_id FROM smtp_company c JOIN smtp_service s ON"
            + " c.service_id=s.id WHERE s.data_mode=? ORDER BY c.company_id",
        (org.springframework.jdbc.core.RowCallbackHandler)
            r ->
                companies.computeIfAbsent(r.getLong(1), key -> new ArrayList<>()).add(r.getLong(2)),
        mode.name());
    return jdbc.query(
        "SELECT id,name,host,port,use_tls,smtp_user,encrypted_password IS NOT NULL AS"
            + " has_password,verified_senders,revision FROM smtp_service WHERE data_mode=? ORDER BY"
            + " name,id",
        (r, i) ->
            new Service(
                r.getLong("id"),
                r.getString("name"),
                r.getString("host"),
                r.getInt("port"),
                r.getBoolean("use_tls"),
                r.getString("smtp_user"),
                r.getBoolean("has_password"),
                senders(r.getString("verified_senders")),
                companies.getOrDefault(r.getLong("id"), List.of()),
                r.getLong("revision")),
        mode.name());
  }

  private List<String> senders(String value) {
    try {
      return List.of(json.readValue(value, String[].class));
    } catch (tools.jackson.core.JacksonException e) {
      throw new IllegalStateException("Invalid stored senders", e);
    }
  }

  @PostMapping
  @Transactional
  public void create(@RequestBody Change c, Principal actor) throws java.io.IOException {
    save(null, c, actor);
  }

  @PutMapping("/{id}")
  @Transactional
  public void update(@PathVariable long id, @RequestBody Change c, Principal actor)
      throws java.io.IOException {
    save(id, c, actor);
  }

  private void save(Long id, Change c, Principal actor) throws java.io.IOException {
    if (c.name() == null
        || c.name().isBlank()
        || c.name().length() > 150
        || c.host() == null
        || !c.host().matches("[a-zA-Z0-9:.%-]{1,253}")
        || c.port() < 1
        || c.port() > 65535
        || c.user() == null
        || c.user().length() > 254
        || c.verifiedSenders() == null
        || c.assignedCompanyIds() == null
        || c.verifiedSenders().size() > 100
        || c.assignedCompanyIds().size() > 1000
        || c.password() != null && c.password().length() > 2048) throw bad("Invalid mail service");
    for (String address : c.verifiedSenders()) {
      try {
        new InternetAddress(address, true).validate();
      } catch (MessagingException e) {
        throw bad("Invalid sender address");
      }
    }
    String senders = json.writeValueAsString(c.verifiedSenders());
    String password = c.password() == null || c.password().isEmpty() ? null : c.password();
    if (password != null && c.clearPassword()) throw bad("Cannot replace and clear a password");
    String purpose = purpose(c.host(), c.port(), c.user(), c.useTls());
    String token = password == null ? null : secrets.encrypt(password, purpose);
    try {
      if (id == null) {
        jdbc.update(
            "INSERT INTO"
                + " smtp_service(data_mode,name,host,port,use_tls,smtp_user,encrypted_password,verified_senders)"
                + " VALUES(?,?,?,?,?,?,?,?)",
            mode.name(),
            c.name().strip(),
            c.host(),
            c.port(),
            c.useTls(),
            c.user(),
            token,
            senders);
        id = jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
      } else {
        var old =
            jdbc.queryForList(
                "SELECT host,port,use_tls,smtp_user,encrypted_password FROM smtp_service WHERE"
                    + " data_mode=? AND id=? FOR UPDATE",
                mode.name(),
                id);
        if (old.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        if (token == null && !c.clearPassword() && old.get(0).get("encrypted_password") != null) {
          var row = old.get(0);
          if (!Objects.equals(c.host(), row.get("host"))
              || c.port() != ((Number) row.get("port")).intValue()
              || !Objects.equals(c.user(), row.get("smtp_user"))
              || !Objects.equals(c.useTls(), row.get("use_tls")))
            throw bad("Enter or clear the password when changing the connection");
          token = (String) row.get("encrypted_password");
        }
        RuleController.checkRevision(
            jdbc.update(
                "UPDATE smtp_service SET"
                    + " name=?,host=?,port=?,use_tls=?,smtp_user=?,encrypted_password=?,verified_senders=?,revision=revision+1"
                    + " WHERE id=? AND data_mode=? AND revision=?",
                c.name().strip(),
                c.host(),
                c.port(),
                c.useTls(),
                c.user(),
                token,
                senders,
                id,
                mode.name(),
                c.revision()));
        jdbc.update("DELETE FROM smtp_company WHERE service_id=?", id);
      }
      for (long company : new TreeSet<>(c.assignedCompanyIds())) {
        if (jdbc.update(
                "INSERT INTO smtp_company(service_id,company_id) SELECT ?,id FROM console_company"
                    + " WHERE id=? AND data_mode=?",
                id,
                company,
                mode.name())
            != 1) throw bad("Unknown company in this mode");
      }
      audit.record(actor.getName(), "smtp.save", id);
    } catch (DuplicateKeyException e) {
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Mail service name already exists");
    }
  }

  @DeleteMapping("/{id}")
  @Transactional
  public void remove(@PathVariable long id, @RequestParam long revision, Principal actor) {
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM alert_channel WHERE smtp_id=? AND data_mode=?",
            Integer.class,
            id,
            mode.name())
        > 0)
      throw new ResponseStatusException(
          HttpStatus.CONFLICT, "Mail service is assigned to a notification channel");
    RuleController.checkRevision(
        jdbc.update(
            "DELETE FROM smtp_service WHERE id=? AND data_mode=? AND revision=?",
            id,
            mode.name(),
            revision));
    audit.record(actor.getName(), "smtp.delete", id);
  }

  @PostMapping("/{id}/test")
  public void test(@PathVariable long id, Principal actor) {
    var mail = senderFor(id, mode.name());
    try {
      mail.testConnection();
    } catch (MessagingException e) {
      throw new ResponseStatusException(
          HttpStatus.BAD_GATEWAY, "SMTP connection or authentication failed");
    }
    audit.record(actor.getName(), "smtp.test", id);
  }

  private String purpose(String host, int port, String user, boolean tls) {
    return purpose(mode.name(), host, port, user, tls);
  }

  private static String purpose(
      String workspace, String host, int port, String user, boolean tls) {
    return String.join(
        "|", "smtp", workspace, host, Integer.toString(port), user, Boolean.toString(tls));
  }

  JavaMailSenderImpl senderFor(long id, String workspace) {
    return jdbc
        .query(
            "SELECT host,port,use_tls,smtp_user,encrypted_password FROM smtp_service WHERE id=?"
                + " AND data_mode=?",
            (r, i) ->
                connection(
                    workspace,
                    r.getString("host"),
                    r.getInt("port"),
                    r.getBoolean("use_tls"),
                    r.getString("smtp_user"),
                    r.getString("encrypted_password")),
            id,
            workspace)
        .stream()
        .findFirst()
        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
  }

  private JavaMailSenderImpl connection(
      String workspace, String host, int port, boolean tls, String user, String token) {
    var sender = new JavaMailSenderImpl();
    sender.setHost(host);
    sender.setPort(port);
    var properties = sender.getJavaMailProperties();
    properties.setProperty("mail.smtp.connectiontimeout", "5000");
    properties.setProperty("mail.smtp.timeout", "5000");
    properties.setProperty("mail.smtp.writetimeout", "5000");
    properties.setProperty("mail.smtp.ssl.checkserveridentity", "true");
    if (tls && port == 465) properties.setProperty("mail.smtp.ssl.enable", "true");
    else if (tls) {
      properties.setProperty("mail.smtp.starttls.enable", "true");
      properties.setProperty("mail.smtp.starttls.required", "true");
    }
    if (!user.isBlank()) {
      properties.setProperty("mail.smtp.auth", "true");
      sender.setUsername(user);
      sender.setPassword(secrets.decrypt(token, purpose(workspace, host, port, user, tls)));
    }
    return sender;
  }

  private static ResponseStatusException bad(String message) {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
  }
}
