package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;

class SnapshotServiceTest {
  @Test
  void recordsSuccessAfterTheSnapshotReadCompletes() {
    var jdbc = mock(JdbcTemplate.class);
    var engine = mock(com.mt5.lex.risk.engine.RiskEngine.class);
    var service = new SnapshotService(jdbc, engine);
    long source = 103;
    var started = Instant.parse("2026-12-09T09:00:00Z");
    var previous = started.minusSeconds(30);
    when(jdbc.queryForObject(anyString(), eq(Timestamp.class), any(Object[].class)))
        .thenReturn(Timestamp.from(previous));
    var snapshot =
        new SourceAdapter.Snapshot(
            List.of(),
            List.of(),
            new ObjectMapper().createObjectNode(),
            Instant.EPOCH,
            true,
            false);

    service.replace(source, started, previous, snapshot);

    var sql = ArgumentCaptor.forClass(String.class);
    var args = ArgumentCaptor.forClass(Object[].class);
    verify(jdbc).update(sql.capture(), args.capture());
    assertTrue(sql.getValue().contains("last_success_at=?"));
    assertTrue(((Timestamp) args.getValue()[1]).toInstant().isAfter(started));
  }
}
