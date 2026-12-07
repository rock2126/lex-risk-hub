package com.mt5.lex.risk.rules;

import java.util.Map;

/** Rule definitions may also be driven by an authenticated, enriched event feed. */
public final class SourceRequirements {
  private static final Map<Integer, String> sqlRequirements =
      Map.of(
          6,
          "需要实时 Tick 源",
          11,
          "需要实时 Tick 源",
          66,
          "需要账户关联标识",
          69,
          "需要账户关联标识",
          79,
          "需要成交对应的请求价格",
          74,
          "需要完整休眠窗口和开户时间");

  private SourceRequirements() {}

  public static Map<Integer, String> missing(long source) {
    if (source == 103) return sqlRequirements;
    return Map.of();
  }
}
