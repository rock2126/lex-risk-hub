package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;

import java.time.*;
import java.util.ArrayList;
import org.junit.jupiter.api.Test;
import org.trade.market.mt5.mt5.*;

class NativeQuotesTest {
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
