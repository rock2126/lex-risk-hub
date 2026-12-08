package com.mt5.lex.risk.alerts;

import com.mt5.lex.risk.security.CompanyVisibility;
import com.mt5.lex.risk.security.ConsoleIdentity;
import com.mt5.lex.risk.security.ConsoleUsers;
import jakarta.servlet.http.HttpSession;
import java.io.IOException;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.session.Session;
import org.springframework.session.SessionRepository;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

@RestController
public class AlertStream {
  private final com.mt5.lex.risk.DataMode mode;

  private final ConsoleUsers users;

  private static final class Client {
    final SseEmitter emitter = new SseEmitter(600000L);
    long cursor;
    final String mode;

    final ConsoleIdentity identity;
    final String sessionId;

    Client(String mode, long cursor, ConsoleIdentity identity, HttpSession session) {
      this.mode = mode;
      this.identity = identity;
      this.sessionId = session.getId();
      this.cursor = cursor;
    }
  }

  private final JdbcTemplate jdbc;
  private final SessionRepository<? extends Session> sessions;
  private final Set<Client> clients = ConcurrentHashMap.newKeySet();

  public AlertStream(
      com.mt5.lex.risk.DataMode mode,
      JdbcTemplate jdbc,
      ConsoleUsers users,
      SessionRepository<? extends Session> sessions) {
    this.sessions = sessions;
    this.mode = mode;
    this.jdbc = jdbc;
    this.users = users;
  }

  @GetMapping(value = "/api/alerts/stream", produces = "text/event-stream")
  public SseEmitter subscribe(
      @RequestHeader(value = "Last-Event-ID", required = false) Long lastId,
      @RequestParam(required = false) Long afterId,
      @AuthenticationPrincipal ConsoleIdentity identity,
      HttpSession session)
      throws IOException {
    long latest =
        jdbc.queryForObject(
            "SELECT COALESCE(MAX(id),0) FROM retained_risk_alert WHERE data_mode=?"
                + CompanyVisibility.of(identity).rules(),
            Long.class,
            mode.name());
    Long cursor = lastId != null ? lastId : afterId;
    var client =
        new Client(
            mode.name(),
            cursor == null ? latest : Math.max(0, Math.min(cursor, latest)),
            identity,
            session);
    client.emitter.onCompletion(() -> clients.remove(client));
    client.emitter.onTimeout(() -> clients.remove(client));
    client.emitter.onError(e -> clients.remove(client));
    client.emitter.send(
        SseEmitter.event().name("ready").id(String.valueOf(client.cursor)).data(client.cursor));
    clients.add(client);
    return client.emitter;
  }

  @Scheduled(fixedDelay = 5000)
  public void publish() {
    for (var client : clients) {
      if (!authorized(client)) {
        clients.remove(client);
        client.emitter.complete();
        continue;
      }
      var rows =
          jdbc.queryForList(
              "SELECT id,summary,priority FROM retained_risk_alert WHERE id>? AND data_mode=?"
                  + CompanyVisibility.of(client.identity).rules()
                  + " ORDER BY id"
                  + " LIMIT 100",
              client.cursor,
              client.mode);
      try {
        if (rows.isEmpty()) client.emitter.send(SseEmitter.event().comment("heartbeat"));
        for (var row : rows) {
          long id = ((Number) row.get("id")).longValue();
          client.emitter.send(SseEmitter.event().name("alert").id(String.valueOf(id)).data(row));
          client.cursor = id;
        }
      } catch (IOException | IllegalStateException closed) {
        clients.remove(client);
        client.emitter.complete();
      }
    }
  }

  private boolean authorized(Client client) {
    try {
      var session = sessions.findById(client.sessionId);
      if (session == null) return false;
      Object stored =
          session.getAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY);
      if (!(stored instanceof SecurityContext context)) return false;
      var auth = context.getAuthentication();
      return auth != null
          && auth.getPrincipal() instanceof ConsoleIdentity identity
          && identity.id() == client.identity.id()
          && identity.revision() == client.identity.revision()
          && users.current(identity);
    } catch (IllegalStateException expired) {
      return false;
    }
  }
}
