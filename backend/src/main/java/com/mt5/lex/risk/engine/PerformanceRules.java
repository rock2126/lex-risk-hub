package com.mt5.lex.risk.engine;

import static com.mt5.lex.risk.engine.RuleWindow.*;

import java.time.*;
import java.util.*;

final class PerformanceRules {
  static List<Hit> evaluate(int type, RuleWindow w) {
    List<Hit> out = new ArrayList<>();
    var byLogin = group(type == 74 ? w.history() : w.scopedHistory(), MarketEvent::login);
    for (var account : w.accounts()) {
      var history = byLogin.getOrDefault(account.login(), List.of());
      double seconds =
          w.params().has("windowHours")
              ? w.threshold("windowHours") * 3600
              : w.params().path("windowDays").asDouble(30) * 86400;
      var closed = select(w.recent(history, seconds), r -> r.kind().equals("close"));
      switch (type) {
        case 64 -> scalping(w, account, closed, out);
        case 65, 67 -> symbolPerformance(type, w, account, closed, out);
        case 68, 72 -> daily(type, w, account, history, closed, out);
        case 70 -> {
          int count = 0;
          long previous = Long.MIN_VALUE / 2;
          for (var r : closed)
            if (Set.of("so", "stopout", "stop_out")
                .contains(r.text("reason").toLowerCase(Locale.ROOT))) {
              long time = r.time().getEpochSecond();
              if (time - previous > w.threshold("eventGapSec")) count++;
              previous = time;
            }
          if (count >= w.threshold("stopOutsAtLeast"))
            hit(out, account.login(), count, account, "独立强平次数");
        }
        case 71 -> precision(w, account, closed, out);
        case 73 -> {
          int streak = 0, maximum = 0, losses = 0;
          if (!complete(closed, "netProfitUsd")) break;
          for (var r : closed) {
            double net = r.number("netProfitUsd");
            streak = net > 0 ? streak + 1 : 0;
            maximum = Math.max(maximum, streak);
            if (net < 0) losses++;
          }
          if (maximum >= w.threshold("streakAtLeast")
              || w.threshold("noLossMinLots") > 0
                  && losses == 0
                  && sum(closed, MarketEvent::standardLots) >= w.threshold("noLossMinLots"))
            hit(out, account.login(), maximum, account, "连续盈利交易");
        }
        case 74, 75, 76 -> sessions(type, w, account, history, closed, out);
        case 78 -> churn(w, account, history, out);
        default -> {}
      }
    }
    return out;
  }

  private static boolean complete(List<MarketEvent> rows, String field) {
    return rows.stream().allMatch(r -> Double.isFinite(r.number(field)));
  }

  private static double factor(List<MarketEvent> rows) {
    if (!complete(rows, "netProfitUsd")) return Double.NaN;
    double wins = sum(rows, r -> Math.max(0, r.number("netProfitUsd"))),
        loss = -sum(rows, r -> Math.min(0, r.number("netProfitUsd")));
    return loss > 0 ? wins / loss : wins > 0 ? Double.POSITIVE_INFINITY : 0;
  }

  private static double wins(List<MarketEvent> rows) {
    return complete(rows, "netProfitUsd")
        ? mean(rows, r -> r.number("netProfitUsd") > 0 ? 100 : 0)
        : Double.NaN;
  }

  private static void scalping(
      RuleWindow w, MarketEvent a, List<MarketEvent> closes, List<Hit> out) {
    var valid =
        select(
            closes,
            r ->
                r.number("priceOpen") > 0
                    && r.number("priceClose") > 0
                    && r.number("holdingSec") >= 0);
    double pips =
        mean(
            valid,
            r ->
                (r.number("priceClose") - r.number("priceOpen"))
                    * r.sign()
                    / r.data().path("pipSize").asDouble(r.number("point") * 10));
    if (valid.size() > w.threshold("tradesAbove")
        && mean(valid, r -> r.number("holdingSec")) < w.threshold("holdingBelowSec")
        && pips >= w.threshold("pipsMin")
        && pips <= w.threshold("pipsMax")) hit(out, a.login(), valid.size(), a, "短线交易画像");
  }

  private static void symbolPerformance(
      int type, RuleWindow w, MarketEvent a, List<MarketEvent> closes, List<Hit> out) {
    group(closes, MarketEvent::symbol)
        .forEach(
            (symbol, rows) -> {
              if (type == 65) {
                double pf = factor(rows);
                if (rows.size() > w.threshold("tradesAbove")
                    && pf > w.threshold("profitFactorAbove"))
                  hit(out, a.login() + "|" + symbol, pf, a, "品种盈利因子");
              } else {
                double net = sum(rows, r -> r.number("netProfitUsd")),
                    swap = sum(rows, r -> r.number("swapUsd"));
                if (rows.size() >= w.threshold("minTrades")
                    && net > 0
                    && swap > 0
                    && swap / net > w.threshold("swapShareAbove")
                    && mean(rows, r -> r.number("holdingSec")) / 86400
                        > w.threshold("avgHoldingDaysAbove"))
                  hit(out, a.login() + "|" + symbol, swap / net, a, "隔夜利息占比");
              }
            });
  }

  private static void daily(
      int type,
      RuleWindow w,
      MarketEvent a,
      List<MarketEvent> history,
      List<MarketEvent> closes,
      List<Hit> out) {
    var today =
        w.event()
            .time()
            .plusSeconds(
                a.data().path("tzOffsetMin").asLong() * 60
                    - a.data().path("tradingDayStartHour").asLong() * 3600)
            .atZone(ZoneOffset.UTC)
            .toLocalDate();
    var first = today.minusDays((long) w.threshold(type == 68 ? "windowDays" : "baselineDays"));
    var eligible =
        select(history, r -> r.kind().equals("close") && !r.businessDay().isBefore(first));
    var days = group(eligible, r -> r.businessDay().toString());
    String field = type == 68 ? "netProfitUsd" : "profitUsd";
    double[] past =
        days.entrySet().stream()
            .filter(e -> e.getKey().compareTo(today.toString()) < 0)
            .mapToDouble(e -> sum(e.getValue(), r -> r.number(field)))
            .toArray();
    double sd = deviation(past);
    if (type == 68) {
      double sharpe = sd > 0 ? Arrays.stream(past).average().orElse(0) / sd * Math.sqrt(252) : 0;
      if (past.length >= w.threshold("minActiveDays") && sharpe > w.threshold("sharpeAbove"))
        hit(out, a.login(), sharpe, a, "年化日盈亏夏普比率");
      else if (closes.size() > w.threshold("tradesAbove")
          && wins(closes) > w.threshold("winRateAbovePct")
          && factor(closes) > w.threshold("profitFactorAbove"))
        hit(out, a.login(), wins(closes), a, "异常交易胜率 %");
    } else {
      double current = sum(days.getOrDefault(today.toString(), List.of()), r -> r.number(field));
      double value = w.flag("includeLosses") ? Math.abs(current) : current;
      if (w.threshold("absUsdAbove") > 0 && value > w.threshold("absUsdAbove")
          || w.threshold("stdevMultiple") > 0
              && sd > 0
              && past.length >= w.threshold("minActiveDays")
              && value > sd * w.threshold("stdevMultiple"))
        hit(out, a.login(), current, a, "日盈亏突变 USD");
    }
  }

  private static void precision(
      RuleWindow w, MarketEvent a, List<MarketEvent> closes, List<Hit> out) {
    var levels = new HashMap<String, List<Boolean>>();
    for (var r : closes) {
      String reason = r.text("reason").toLowerCase(Locale.ROOT);
      boolean sl = Set.of("sl", "stoploss", "stop_loss").contains(reason);
      boolean tp = Set.of("tp", "takeprofit", "take_profit").contains(reason);
      if (!(sl && w.flag("includeSl") || tp && w.flag("includeTp"))) continue;
      double level = r.number(sl ? "priceSL" : "priceTP");
      if (!(level > 0 && r.number("point") > 0 && r.number("priceClose") > 0)) continue;
      levels
          .computeIfAbsent(r.symbol(), s -> new ArrayList<>())
          .add(
              Math.abs(r.number("priceClose") - level)
                  <= Math.max(.5, w.threshold("tolerancePoints")) * r.number("point"));
    }
    levels.forEach(
        (s, values) -> {
          double rate = values.stream().filter(b -> b).count() * 100d / values.size();
          if (values.size() >= w.threshold("minFills") && rate > w.threshold("exactRateAbovePct"))
            hit(out, a.login() + "|" + s, rate, a, "止损止盈精确成交率 %");
        });
  }

  private static void sessions(
      int type,
      RuleWindow w,
      MarketEvent a,
      List<MarketEvent> history,
      List<MarketEvent> closes,
      List<Hit> out) {
    var now = w.event().time();
    if (type == 74) {
      var start = now.minusSeconds((long) w.threshold("activityHours") * 3600);
      var earliest = start.minusSeconds((long) w.threshold("dormantDays") * 86400);
      if (a.text("createdAt").isEmpty() || Instant.parse(a.text("createdAt")).isAfter(earliest))
        return;
      if (history.stream()
          .anyMatch(
              r ->
                  (r.open() || r.kind().equals("close"))
                      && r.time().isBefore(start)
                      && !r.time().isBefore(earliest))) return;
      group(
              select(
                  history,
                  r ->
                      r.open()
                          && !r.time().isBefore(start)
                          && r.number("priceOpen") > 0
                          && RuleScope.matches(w.config(), r, false)),
              MarketEvent::symbol)
          .forEach(
              (s, rows) -> {
                double lots = sum(rows, MarketEvent::standardLots);
                if (lots > w.threshold("lotsAbove"))
                  hit(out, a.login() + "|" + s, lots, a, "休眠账户恢复交易手数");
              });
      return;
    }
    int start = w.params().path("sessionStartHourUtc").asInt(),
        end = w.params().path("sessionEndHourUtc").asInt();
    if (type == 76) {
      var valid =
          select(
              closes,
              r ->
                  r.data().hasNonNull("openTimeUtc")
                      && r.number("priceOpen") > 0
                      && r.number("priceClose") > 0);
      var session = select(valid, r -> inSession(Instant.parse(r.text("openTimeUtc")), start, end));
      double share = session.size() * 100d / valid.size();
      if (valid.size() >= w.threshold("minTrades")
          && share > w.threshold("concentrationPctAbove")
          && wins(session) > w.threshold("winRatePctAbove"))
        hit(out, a.login(), share, a, "时段交易集中度 %");
      return;
    }
    if (start < end ? now.atZone(ZoneOffset.UTC).getHour() < start : !inSession(now, start, end))
      return;
    var today = sessionDate(now, start, end);
    group(select(history, r -> r.open() && inSession(r.time(), start, end)), MarketEvent::symbol)
        .forEach(
            (symbol, rows) -> {
              var daily = group(rows, r -> sessionDate(r.time(), start, end).toString());
              double current =
                  sum(daily.getOrDefault(today.toString(), List.of()), MarketEvent::standardLots);
              var first = today.minusDays((long) w.threshold("baselineDays")).toString();
              double baseline =
                  daily.entrySet().stream()
                      .filter(
                          e ->
                              e.getKey().compareTo(first) >= 0
                                  && e.getKey().compareTo(today.toString()) < 0)
                      .mapToDouble(e -> sum(e.getValue(), MarketEvent::standardLots))
                      .filter(n -> n > 0)
                      .average()
                      .orElse(Double.NaN);
              if (current >= w.threshold("minLots") && current > baseline * w.threshold("multiple"))
                hit(out, a.login() + "|" + symbol, current, a, "时段交易量突增");
            });
  }

  private static void churn(RuleWindow w, MarketEvent a, List<MarketEvent> history, List<Hit> out) {
    var window = w.recent(history, w.threshold("windowDays") * 86400);
    var cash =
        select(
            window,
            r ->
                r.kind().equals("balance")
                    && (r.text("balanceKind").isEmpty()
                        || Set.of("deposit", "withdraw").contains(r.text("balanceKind"))
                        || w.flag("includeTransfers")
                            && Set.of("transfer", "transfer_in", "transfer_out")
                                .contains(r.text("balanceKind"))));
    if (!complete(cash, "amountUsd")) return;
    List<Double> ratios = new ArrayList<>();
    for (int i = 0; i < cash.size(); ) {
      var dep = cash.get(i++);
      double deposit = dep.number("amountUsd");
      if (deposit <= 0) continue;
      double withdrawals = 0;
      Instant last = dep.time();
      while (i < cash.size() && cash.get(i).number("amountUsd") <= 0) {
        var row = cash.get(i++);
        withdrawals -= row.number("amountUsd");
        last = row.time();
      }
      if (withdrawals < deposit * w.threshold("fullCyclePct") / 100) continue;
      Instant end = last;
      double turnover =
          sum(
              select(
                  window,
                  r -> r.open() && !r.time().isBefore(dep.time()) && !r.time().isAfter(end)),
              r -> r.number("notionalUsd"));
      if (Double.isFinite(turnover)) ratios.add(turnover / deposit * 100);
    }
    if (ratios.size() >= w.threshold("minCycles")
        && ratios.stream().mapToDouble(v -> v).average().orElse(Double.NaN)
            < w.threshold("volumeBelowPct")) hit(out, a.login(), ratios.size(), a, "低交易量出入金循环");
  }
}
