package com.mt5.lex.risk.engine;

import static com.mt5.lex.risk.engine.RuleWindow.*;

import com.mt5.lex.risk.SymbolCategories;
import java.util.*;

final class TradeRules {
  static String quoteSummary(String name, tools.jackson.databind.JsonNode rule, Hit hit) {
    var params = rule.path("params");
    String unit = "percent".equals(params.path("mode").asText()) ? "%" : " 点";
    String metric = java.math.BigDecimal.valueOf(hit.value()).stripTrailingZeros().toPlainString();
    return name + " · " + hit.evidence().symbol() + " " + params.path("timeWindowSec").asInt()
        + "s 报价波动 " + metric + unit + "（阈值 " + params.path("maxFluctuation").asText() + unit + "）";
  }

  static double quoteMove(
      tools.jackson.databind.JsonNode params, double low, double high, double point) {
    boolean percent = "percent".equals(params.path("mode").asText());
    double divisor = percent ? low : point;
    if (!(divisor > 0)
        || !Double.isFinite(low)
        || !Double.isFinite(high)
        || !Double.isFinite(divisor)) return Double.NaN;
    var range = java.math.BigDecimal.valueOf(high).subtract(java.math.BigDecimal.valueOf(low));
    if (percent) range = range.movePointRight(2);
    return range
        .divide(java.math.BigDecimal.valueOf(divisor), java.math.MathContext.DECIMAL64)
        .doubleValue();
  }

  static List<Hit> evaluate(int type, RuleWindow w, SymbolCategories.Rules mappings) {
    MarketEvent e = w.event();
    if (!RuleScope.matches(w.config(), e, false)) return List.of();
    List<Hit> out = new ArrayList<>();
    String dimension = e.login() + "|" + e.symbol();
    var p = w.params();
    switch (type) {
      case 1 -> {
        boolean demo =
            e.data().path("isDemo").asBoolean()
                || e.text("group")
                    .toLowerCase(Locale.ROOT)
                    .matches(".*(?:^|[\\\\/_-])demo(?:[\\\\/_-]|$).*");
        double max = p.path("lotMax").asDouble();
        if (e.open()
            && !(w.flag("ignoreDemoAccounts") && demo)
            && e.lots() >= w.threshold("lotThreshold")
            && (max == 0 || e.lots() < max)) hit(out, dimension, e.lots(), e, "单笔开仓手数");
      }
      case 2 -> {
        boolean cent =
            tokens(w.option("centGroupKeywords")).stream()
                .anyMatch(s -> RuleScope.wildcard(e.text("group"), s));
        // MT5 adapters already convert USC to USD. The group override covers legacy feeds
        // whose currency code does not identify their cent denomination.
        double value = e.number("notionalUsd") / (cent && !"USC".equals(e.text("currency")) ? 100 : 1);
        if (e.open() && value >= w.threshold("usdThreshold"))
          hit(out, dimension, value, e, "开仓名义金额 USD");
      }
      case 3 -> {
        if (!(e.open() || e.kind().equals("pending") && w.flag("countPendingOrders"))) break;
        boolean category = w.option("aggregation").equals("category");
        String unit = category ? categoryOf(e, mappings) : e.symbol();
        if (unit.isEmpty()) break;
        var trades =
            select(
                w.recent(w.scopedHistory(), w.threshold("timeWindowSec")),
                r ->
                    r.login().equals(e.login())
                        && (r.open() || r.kind().equals("pending") && w.flag("countPendingOrders"))
                        && r.sign() == e.sign()
                        && unit.equals(category ? categoryOf(r, mappings) : r.symbol()));
        double lots = sum(trades, MarketEvent::lots);
        if (trades.size() >= w.threshold("minOrderCount")
            && lots >= w.threshold("totalLotsThreshold"))
          hit(out, e.login() + "|" + unit + "|" + e.sign(), lots, e, "窗口累计手数");
      }
      case 4 -> {
        if (e.kind().equals("close")
            && e.number("holdingSec") < w.threshold("durationThresholdSec")
            && e.lots() >= w.threshold("minCloseLot")
            && e.number("profit") >= w.threshold("minCloseProfit")
            && (w.threshold("minCloseUsdValue") == 0
                || e.number("notionalUsd") >= w.threshold("minCloseUsdValue")))
          hit(out, dimension, e.number("profit"), e, "短时平仓盈利");
      }
      case 8 -> {
        var accounts = tokens(w.option("accounts"));
        String action =
            switch (e.kind()) {
              case "pending" -> "pending";
              case "trigger" -> "activated";
              case "open" -> "open";
              default -> "";
            };
        for (var allowed : p.path("actions"))
          if (allowed.asText().equals(action)
              && !accounts.isEmpty()
              && RuleScope.matches(e.login(), accounts, true)
              && e.lots() >= w.threshold("minLots")) hit(out, dimension, e.lots(), e, "关注账号交易");
      }
      case 9 -> {
        if (!e.open()) break;
        var closes = w.recent(w.scopedHistory(), w.threshold("maxReverseIntervalSec"));
        boolean reversed =
            closes.stream()
                .anyMatch(
                    r ->
                        r.kind().equals("close")
                            && r.login().equals(e.login())
                            && r.symbol().equals(e.symbol())
                            && r.sign() != e.sign());
        if (reversed
            && (e.lots() >= w.threshold("minReverseLot")
                || w.threshold("minReverseUsdValue") > 0
                    && e.number("notionalUsd") >= w.threshold("minReverseUsdValue")))
          hit(out, dimension, e.lots(), e, "短时反向开仓");
      }
      case 10 -> {
        if (!e.kind().equals("balance") || !allowedComment(w, e)) break;
        double amount = cash(e);
        if (w.option("mode").equals("daily_cumulative")) {
          var cashRows =
              select(
                  w.recent(w.scopedHistory(), 86400),
                  r ->
                      r.kind().equals("balance")
                          && r.login().equals(e.login())
                          && r.businessDay().equals(e.businessDay())
                          && Math.signum(cash(r)) == Math.signum(cash(e))
                          && allowedComment(w, r));
          amount = sum(cashRows, TradeRules::cash);
        }
        boolean usdt =
            e.text("fundingCurrency").equals("USDT")
                || e.text("currency").equals("USDT")
                || e.text("comment").toUpperCase(Locale.ROOT).contains("USDT");
        double limit =
            w.threshold(
                amount < 0
                    ? "withdrawThreshold"
                    : usdt && w.threshold("usdtThreshold") > 0
                        ? "usdtThreshold"
                        : "depositThreshold");
        if (limit > 0 && Math.abs(amount) >= limit)
          hit(out, e.login() + (amount >= 0 ? "|deposit" : "|withdraw"), amount, e, "出入金额");
      }
      case 11 -> {
        if (!e.kind().equals("tick")) break;
        var ticks =
            select(
                w.recent(w.scopedHistory(), w.threshold("timeWindowSec")),
                r -> r.kind().equals("tick") && r.symbol().equals(e.symbol()));
        if (ticks.size() < w.threshold("minTicksInWindow")) break;
        var bids = ticks.stream().mapToDouble(r -> r.number("bid")).summaryStatistics();
        double move = quoteMove(p, bids.getMin(), bids.getMax(), e.number("point"));
        if (move >= w.threshold("maxFluctuation")) hit(out, e.symbol(), move, e, "报价波动");
      }
      case 19 -> grid(w, out, dimension);
      default -> {}
    }
    return out;
  }

  private static double cash(MarketEvent e) {
    return e.number("amount") / (e.text("currency").equals("USC") ? 100 : 1);
  }

  private static boolean allowedComment(RuleWindow w, MarketEvent e) {
    String comment = e.text("comment").toLowerCase(Locale.ROOT);
    var include =
        Arrays.stream(w.option("includeKeywords").split("[,，]"))
            .map(String::strip)
            .filter(s -> !s.isEmpty())
            .toList();
    var exclude =
        Arrays.stream(w.option("excludeKeywords").split("[,，]"))
            .map(String::strip)
            .filter(s -> !s.isEmpty())
            .toList();
    java.util.function.Predicate<String> match =
        word ->
            word.contains("*") || word.contains("?")
                ? RuleScope.wildcard(comment, word)
                : comment.startsWith(word.toLowerCase(Locale.ROOT));
    return exclude.stream().noneMatch(match)
        && (include.isEmpty() || include.stream().anyMatch(match))
        && (w.flag("alertOnReverse") || !comment.matches(".*\\b(refund|reverse|reversal)\\b.*"));
  }

  private static void grid(RuleWindow w, List<Hit> out, String dimension) {
    var e = w.event();
    if (!e.open()) return;
    var rows =
        select(
            w.recent(w.scopedHistory(), w.threshold("windowHours") * 3600),
            r -> r.login().equals(e.login()) && r.symbol().equals(e.symbol()));
    int chain = 0;
    MarketEvent previous = null;
    for (var row : rows) {
      if (!row.open()) continue;
      boolean losing = false;
      if (previous != null) {
        String position = previous.text("positionId");
        boolean closedLoss =
            rows.stream()
                .anyMatch(
                    r ->
                        r.kind().equals("close")
                            && r.text("positionId").equals(position)
                            && !r.time().isAfter(row.time())
                            && r.number("profit") + r.data().path("swap").asDouble() < 0);
        boolean held = w.positions().stream().anyMatch(r -> r.text("positionId").equals(position));
        losing =
            closedLoss
                || held
                    && (row.number("priceOpen") - previous.number("priceOpen")) * previous.sign()
                        < 0;
      }
      chain =
          previous != null
                  && losing
                  && row.sign() == previous.sign()
                  && row.lots() >= previous.lots() * w.threshold("sizeRatio")
              ? chain + 1
              : 1;
      previous = row;
    }
    if (chain >= w.threshold("minEntries")) hit(out, dimension, chain, e, "连续递增加仓");
  }

  private static String categoryOf(MarketEvent event, SymbolCategories.Rules mappings) {
    return mappings
        .match(event.symbol())
        .map(SymbolCategories.Mapping::category)
        .orElseGet(
            () -> {
              String category = mappings.directoryCategory(event.symbol());
              return category != null ? category : event.category();
            });
  }
}
