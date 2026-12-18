package com.mt5.lex.risk.source;

import tools.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.admin.SecretCipher;
import jakarta.annotation.PreDestroy;
import java.net.http.WebSocket;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;
import org.springframework.stereotype.Component;

@Component
public class ManagerApiSources {
  private static final org.slf4j.Logger LOG = org.slf4j.LoggerFactory.getLogger(ManagerApiSources.class);
  private final JdbcTemplate jdbc;
  private final SecretCipher secrets;
  private final ManagerApiClient client;
  private final ObjectMapper mapper;
  private final SourcePolling polling;
  private final ThreadPoolTaskScheduler scheduler;
  private final Map<Long, Session> sessions = new ConcurrentHashMap<>();

  public ManagerApiSources(JdbcTemplate jdbc, SecretCipher secrets, ManagerApiClient client,
      ObjectMapper mapper, SourcePolling polling,
      @Qualifier("managerSourceScheduler") ThreadPoolTaskScheduler scheduler) {
    this.jdbc = jdbc;
    this.secrets = secrets;
    this.client = client;
    this.mapper = mapper;
    this.polling = polling;
    this.scheduler = scheduler;
  }

  @Scheduled(fixedDelay = 1000)
  public void reconcile() {
    var active = jdbc.query("""
        SELECT m.*,s.revision FROM manager_api_source m JOIN risk_source s ON s.id=m.source_id
        WHERE s.mode='LIVE' AND s.active ORDER BY s.id
        """, (rs, i) -> new ManagerApiAdapter.Config(rs.getLong("source_id"),
            rs.getString("endpoint"), secrets.decrypt(rs.getString("credential"),
                "manager-source/" + rs.getLong("source_id")),
            rs.getString("server_name"), ZoneId.of(rs.getString("server_zone")), rs.getLong("revision")));
    var ids = new HashSet<Long>();
    for (var config : active) {
      ids.add(config.id());
      sessions.compute(config.id(), (id, previous) -> {
        if (previous != null && previous.config.equals(config)) return previous;
        if (previous != null) previous.close();
        var session = new Session(config);
        session.task = scheduler.scheduleWithFixedDelay(session::poll, Duration.ofSeconds(1));
        return session;
      });
    }
    for (long id : new HashSet<>(sessions.keySet()))
      if (!ids.contains(id)) sessions.remove(id).close();
  }

  public String streamState(long source) {
    var session = sessions.get(source);
    return session == null ? "DISCONNECTED" : session.state;
  }

  @PreDestroy
  public void close() {
    sessions.values().forEach(Session::close);
    sessions.clear();
  }

  private final class Session implements WebSocket.Listener {
    private final ManagerApiAdapter.Config config;
    private final ManagerApiAdapter adapter;
    private final StringBuilder message = new StringBuilder();
    private volatile boolean dirty = true, closed;
    private volatile WebSocket socket;
    private volatile String state = "DISCONNECTED";
    private volatile Instant retry = Instant.EPOCH, welcomeDeadline = Instant.EPOCH;
    private Instant lastRead = Instant.EPOCH;
    private ScheduledFuture<?> task;

    Session(ManagerApiAdapter.Config config) {
      this.config = config;
      this.adapter = new ManagerApiAdapter(config, client, mapper, jdbc);
    }

    void poll() {
      if (closed) return;
      Instant now = Instant.now();
      var awaitingWelcome = socket;
      if (awaitingWelcome != null && state.equals("CONNECTING") && now.isAfter(welcomeDeadline)) {
        awaitingWelcome.abort();
        disconnected();
      }
      if (socket == null && !state.equals("CONNECTING") && now.isAfter(retry)) {
        state = "CONNECTING";
        welcomeDeadline = now.plusSeconds(20);
        client.stream(config.endpoint(), config.token(), this).whenComplete((connected, failure) -> {
          if (failure != null) disconnected();
          else if (closed) connected.abort();
          // Only onOpen owns the socket. The peer may already have closed it by now.
        });
      }
      if (Duration.between(lastRead, now).toMillis() < (dirty ? 5000 : 15000)) return;
      dirty = false;
      lastRead = now;
      polling.poll(adapter);
    }

    public void onOpen(WebSocket webSocket) {
      if (closed) { webSocket.abort(); return; }
      message.setLength(0);
      socket = webSocket;
      webSocket.request(1);
    }

    public CompletionStage<?> onText(WebSocket webSocket, CharSequence data, boolean last) {
      if (closed || webSocket != socket) return null;
      message.append(data);
      if (message.length() > 1_048_576) {
        message.setLength(0);
        webSocket.abort();
        disconnected();
      } else if (last) {
        try {
          String type = mapper.readTree(message.toString()).path("type").asText();
          if (type.equals("welcome")) state = "STREAMING";
          else if (type.equals("event")) dirty = true;
          else if (type.equals("error")) {
            webSocket.abort();
            disconnected();
          }
        } catch (tools.jackson.core.JacksonException invalid) {
          LOG.warn("Invalid Manager stream message for source {}", config.id());
          webSocket.abort();
          disconnected();
        } finally {
          message.setLength(0);
        }
      }
      webSocket.request(1);
      return null;
    }

    public CompletionStage<?> onClose(WebSocket webSocket, int status, String reason) {
      if (socket == webSocket) disconnected();
      return null;
    }

    public void onError(WebSocket webSocket, Throwable error) {
      LOG.warn("Manager stream disconnected for source {} ({})", config.id(), error.getClass().getSimpleName());
      if (socket == webSocket) disconnected();
    }

    private void disconnected() {
      retry = Instant.now().plusSeconds(10);
      socket = null;
      state = "DISCONNECTED";
      dirty = true;
    }

    void close() {
      closed = true;
      if (task != null) task.cancel(true);
      var current = socket;
      if (current != null) current.abort();
    }
  }
}
