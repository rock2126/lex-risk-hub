package com.mt5.lex.risk.rules;

import com.mt5.lex.risk.source.NativeQuotes;
import java.util.Map;

/** Rule definitions may also be driven by an authenticated, enriched event feed. */
public final class SourceRequirements {
  private static final Map<Integer, String> sqlRequirements =
      Map.of(6, "需要实时 Tick 源", 11, "需要实时 Tick 源", 80, "需要主行情源与参考行情源");
  private static final Map<Integer, String> managerRequirements =
      Map.of(6, "需要实时 Tick 源", 11, "需要实时 Tick 源", 80, "需要主行情源与参考行情源",
          12, "Manager 快照缺少日切持仓估值和完整日内成交",
          66, "Manager 快照缺少账户身份匹配信息",
          69, "Manager 快照缺少账户身份匹配信息",
          74, "Manager 快照缺少开户时间和完整历史成交",
          79, "Manager 快照缺少历史订单请求价");

  private SourceRequirements() {}

  public static Map<Integer, String> missing(long source) {
    if (source == NativeQuotes.SOURCE || source == NativeQuotes.REFERENCE) {
      var missing = new java.util.LinkedHashMap<Integer, String>();
      for (int type :
          java.util.List.of(
              1, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13, 19, 20, 21, 22, 23, 64, 65, 66, 67, 68, 69, 70,
              71, 72, 73, 74, 75, 76, 77, 78, 79)) missing.put(type, "该原生 MT5 行情源仅提供 Tick 报价");
      if (source != NativeQuotes.SOURCE) missing.put(80, "比价规则归属主行情源");
      else if (NativeQuotes.SOURCE == NativeQuotes.REFERENCE) missing.put(80, "需要主行情源与参考行情源");
      return missing;
    }
    if (source == 103) return sqlRequirements;
    return Map.of(80, "需要主行情源与参考行情源");
  }

  public static Map<Integer, String> missing(long source, String intake) {
    if ("mt5-manager".equals(intake)) return managerRequirements;
    if ("mt5-quotes".equals(intake)
        && source != NativeQuotes.SOURCE && source != NativeQuotes.REFERENCE) {
      var unavailable = new java.util.LinkedHashMap<>(missing(NativeQuotes.SOURCE));
      for (int type : java.util.List.of(6, 11, 80)) unavailable.put(type, "行情源已归档");
      return unavailable;
    }
    return missing(source);
  }
}
