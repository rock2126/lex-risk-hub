package com.mt5.lex.risk.rules;

import static org.junit.jupiter.api.Assertions.*;

import com.mt5.lex.risk.source.NativeQuotes;
import java.util.Set;
import org.junit.jupiter.api.Test;

class SourceRequirementsTest {
  @Test
  void supportedRulesReflectFieldsProvidedByEachFeed() {
    assertEquals(Set.of(6, 11, 80), SourceRequirements.missing(103, "managed").keySet());
    assertEquals(Set.of(6, 11, 12, 66, 69, 74, 79, 80),
        SourceRequirements.missing(1001, "mt5-manager").keySet());
    assertEquals(Set.of(80), SourceRequirements.missing(1002, "api").keySet());
    var nativeRules = SourceRequirements.missing(NativeQuotes.SOURCE, "mt5-quotes");
    assertFalse(nativeRules.containsKey(6));
    assertFalse(nativeRules.containsKey(11));
    assertTrue(nativeRules.containsKey(1));
    assertTrue(SourceRequirements.missing(99999, "mt5-quotes").containsKey(11));
  }
}
