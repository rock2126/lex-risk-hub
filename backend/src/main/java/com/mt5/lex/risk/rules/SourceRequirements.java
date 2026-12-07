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

  private static final Map<Integer, String> vtsRequirements =
      Map.ofEntries(
          Map.entry(2, "需要成交美元名义金额"),
          Map.entry(5, "需要合约大小和敞口换算汇率"),
          Map.entry(6, "需要实时 Tick 源"),
          Map.entry(7, "需要合约大小"),
          Map.entry(10, "需要余额流水"),
          Map.entry(11, "需要实时 Tick 源"),
          Map.entry(12, "需要日初及当前持仓盈亏"),
          Map.entry(20, "需要账户净值及持仓名义金额"),
          Map.entry(21, "需要账户净值及出入金流水"),
          Map.entry(23, "需要账户净值"),
          Map.entry(64, "需要点值与成交持仓时长"),
          Map.entry(66, "需要账户关联标识"),
          Map.entry(69, "需要账户关联标识"),
          Map.entry(70, "需要强平成交原因"),
          Map.entry(71, "需要成交止损止盈与点值"),
          Map.entry(74, "需要完整休眠窗口和开户时间"),
          Map.entry(78, "需要余额流水"));

  private SourceRequirements() {}

  public static Map<Integer, String> missing(long source) {
    if (source == 103) return sqlRequirements;
    if (source == 102) return vtsRequirements;
    return Map.of();
  }
}
