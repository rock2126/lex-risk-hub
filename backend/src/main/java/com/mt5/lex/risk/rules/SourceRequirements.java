package com.mt5.lex.risk.rules;

import java.util.Map;

/** Rule definitions may also be driven by an authenticated, enriched event feed. */
public final class SourceRequirements {
  private static final Map<Integer, String> sqlRequirements =
      Map.of(6, "需要实时 Tick 源", 11, "需要实时 Tick 源", 80, "需要主行情源与参考行情源");

  private SourceRequirements() {}

  public static Map<Integer, String> missing(long source) {
    if (source == com.mt5.lex.risk.source.NativeQuotes.SOURCE || source == 105) {
      var missing = new java.util.LinkedHashMap<Integer, String>();
      for (int type :
          java.util.List.of(
              1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13, 19, 20, 21, 22, 23, 64, 65, 66, 67, 68, 69, 70,
              71, 72, 73, 74, 75, 76, 77, 78, 79)) missing.put(type, "该原生 MT5 行情源仅提供 Tick 报价");
      if (source != com.mt5.lex.risk.source.NativeQuotes.SOURCE) missing.put(80, "比价规则归属主行情源");
      return missing;
    }
    if (source == 103) return sqlRequirements;
    return Map.of(80, "需要主行情源与参考行情源");
  }

  public static Map<Integer, String> missing(long source, String intake) {
    return "mt5-manager".equals(intake) ? sqlRequirements : missing(source);
  }
}
