package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.mt5.lex.risk.rules.LiveRuleTemplates;
import java.time.*;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.trade.market.mt5.*;

class NativeQuotesTest {
  @Test
  void unconfiguredFeedIsIdleAndFreshConfiguredFeedProvisionsBeforeConnecting() {
    var jdbc = mock(JdbcTemplate.class);
    var templates = mock(LiveRuleTemplates.class);
    var configs = mock(NativeQuoteConfiguration.class);
    var feed = new NativeQuotes(false, null, jdbc, null, templates, configs);
    feed.poll();
    verifyNoInteractions(jdbc, templates);
    when(configs.find(1, NativeQuotes.SOURCE)).thenReturn(Optional.of(
        new NativeQuoteConfiguration.Values("host", 443, "1", "test", "broker", "EURUSD")));
    when(configs.referenceConfigured()).thenReturn(true);
    feed.poll();
    verify(templates).provisionNative(NativeQuotes.SOURCE, "broker", false, true);
    verify(jdbc, never()).update(anyString(), any(Object[].class));
  }

  @Test
  void disabledFeedDoesNotClaimOrProvision() {
    var jdbc = mock(JdbcTemplate.class);
    var templates = mock(LiveRuleTemplates.class);
    var configs = mock(NativeQuoteConfiguration.class);
    when(configs.find(2, NativeQuotes.REFERENCE)).thenReturn(Optional.of(
        new NativeQuoteConfiguration.Values("host", 443, "1", "test", "broker", "EURUSD")));
    when(jdbc.queryForList(anyString(), eq(Boolean.class), eq(NativeQuotes.REFERENCE)))
        .thenReturn(List.of(false));
    new NativeQuotes(true, null, jdbc, null, templates, configs).poll();
    verifyNoInteractions(templates);
    verify(jdbc, never()).update(anyString(), any(Object[].class));
  }

  @Test
  void quoteClockSkipsClosedHoursAndResetsAtSessionOrReconnect() {
    var schedule = new SymbolSessions();
    schedule.Quotes = new ArrayList<>();
    for (int i = 0; i < 7; i++) schedule.Quotes.add(new ArrayList<>());
    var session = new Session();
    session.StartTime = 22 * 60;
    session.EndTime = 2 * 60;
    schedule.Quotes.get(1).add(session);
    var offset = ZoneOffset.ofHours(2);
    var start = Instant.parse("2026-12-07T20:00:00Z");
    assertNull(NativeQuotes.sessionStart(schedule, start.minusSeconds(1), offset));
    assertEquals(start, NativeQuotes.sessionStart(schedule, start.plusSeconds(3 * 3600), offset));
    assertNull(NativeQuotes.sessionStart(schedule, start.plusSeconds(4 * 3600), offset));
    assertEquals(
        start, new NativeQuotes.Watch("TEST", start.minusSeconds(120), start).silenceStart());
    var reconnect = start.plusSeconds(123);
    assertEquals(reconnect, new NativeQuotes.Watch("TEST", reconnect, start).silenceStart());
  }
}
