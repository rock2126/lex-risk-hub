package com.mt5.lex.risk.source;

import static org.junit.jupiter.api.Assertions.*;

import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

class Mt5HistoryImportTest {
  private Set<String> expected(int action, int entry, int lots, int closed) {
    return Mt5HistoryImport.expectedIds(Map.of(
        "ticket", "40", "action", action, "entryType", entry, "lots", lots, "closedLots", closed));
  }

  @Test
  void reconcileIndependentLegsAndIgnoreZeroVolume() {
    assertEquals(Set.of("deal:40"), expected(0, 0, 1, 0));
    assertEquals(Set.of("deal:40"), expected(1, 1, 1, 0));
    assertEquals(Set.of("deal:40"), expected(0, 2, 2, 2));
    assertEquals(Set.of("deal:40:in"), expected(1, 2, 2, 0));
    assertEquals(Set.of("deal:40", "deal:40:in"), expected(1, 2, 3, 1));
    assertEquals(Set.of(), expected(1, 2, 0, 0));
    assertEquals(Set.of(), expected(0, 0, 0, 0));
    assertEquals(Set.of("deal:40"), expected(2, 0, 0, 0));
    assertEquals(Set.of(), expected(3, 0, 1, 0));
    assertThrows(IllegalArgumentException.class, () -> expected(1, 4, 2, 1));
  }
}
