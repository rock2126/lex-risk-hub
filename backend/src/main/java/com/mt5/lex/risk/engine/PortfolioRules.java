package com.mt5.lex.risk.engine;

import static com.mt5.lex.risk.engine.RuleWindow.*;

import java.time.*;
import java.util.*;

final class PortfolioRules {
  static List<Hit> evaluate(int type, RuleWindow w) {
    List<Hit> out = new ArrayList<>();
    switch (type) {
      case 5 -> currencyExposure(w, out);
      case 6 -> {
        for (var tick : w.inventory()) {
          if (!tick.kind().equals("tick") || !RuleScope.matches(w.config(), tick, false)) continue;
          double seconds = Duration.between(tick.time(), w.event().time()).toMillis() / 1000d;
          if (seconds >= w.threshold("stopPricingSec"))
            hit(out, tick.symbol(), seconds, tick, "连续未收到报价（秒）");
        }
      }
      case 7 -> {
        for (var entry :
            group(
                    w.positions(),
                    r ->
                        w.option("dimension").equals("group")
                            ? r.text("group") + "|" + core(r.symbol())
                            : r.symbol())
                .entrySet()) {
          double units = sum(entry.getValue(), r -> r.lots() * r.number("unitsPerLot") * r.sign());
          if (Math.abs(units) >= w.threshold("nopThreshold"))
            hit(out, entry.getKey(), units, entry.getValue().get(0), "净敞口单位");
        }
      }
      case 12 -> {
        var scoped = w.scopedHistory();
        var trades =
            select(
                scoped,
                r ->
                    r.kind().equals("close")
                        && r.time()
                            .plusSeconds(r.data().path("tzOffsetMin").asLong() * 60)
                            .atZone(ZoneOffset.UTC)
                            .toLocalDate()
                            .equals(
                                w.event()
                                    .time()
                                    .plusSeconds(r.data().path("tzOffsetMin").asLong() * 60)
                                    .atZone(ZoneOffset.UTC)
                                    .toLocalDate()));
        List<MarketEvent> all = new ArrayList<>(trades);
        all.addAll(w.positions());
        for (var entry : group(all, MarketEvent::symbol).entrySet()) {
          double pnl =
              sum(
                  entry.getValue(),
                  r ->
                      r.kind().equals("close")
                          ? r.number("profitUsd")
                          : w.option("mode").equals("full")
                              ? r.number("profitUsd") - r.number("dayStartProfitUsd")
                              : 0);
          if (w.option("caliber").equals("company")) pnl = -pnl;
          if (pnl >= w.threshold("upperPnl") || pnl <= w.threshold("lowerPnl"))
            hit(out, entry.getKey(), pnl, entry.getValue().get(0), "日内盈亏 USD");
        }
      }
      default -> {
        for (var account : w.accounts()) {
          long age = Duration.between(account.time(), w.event().time()).getSeconds();
          if (age < 0 || age >= 600) continue;
          evaluateAccount(type, w, account, out);
        }
      }
    }
    return out;
  }

  static String core(String symbol) {
    return symbol.replaceFirst("(?i)\\.(r|m|n|j|b)$", "");
  }

  static Map<String, Double> legs(MarketEvent r) {
    var result = new HashMap<String, Double>();
    if (r.data().path("assetLegs").isArray() && !r.data().path("assetLegs").isEmpty()) {
      for (var leg : r.data().path("assetLegs"))
        result.merge(
            leg.required("asset").asText(), leg.required("usd").asDouble(Double.NaN), Double::sum);
      return result;
    }
    String symbol = core(r.symbol()).toUpperCase(Locale.ROOT);
    String base = r.text("baseCurrency"), quote = r.text("quoteCurrency");
    if (base.isEmpty() && symbol.matches("[A-Z]{6}")) {
      base = symbol.substring(0, 3);
      quote = symbol.substring(3);
    }
    if (!base.isEmpty() && !quote.isEmpty()) {
      double units = r.lots() * r.number("unitsPerLot") * r.sign();
      var rates = r.data().path("exposureRates");
      result.put(base, units * rates.path(base).asDouble(base.equals("USD") ? 1 : Double.NaN));
      result.put(
          quote,
          -units
              * r.number("priceOpen")
              * rates.path(quote).asDouble(quote.equals("USD") ? 1 : Double.NaN));
    } else result.put(symbol, r.number("notionalUsd") * r.sign());
    return result;
  }

  private static void currencyExposure(RuleWindow w, List<Hit> out) {
    var positions = w.positions();
    if (positions.isEmpty()) return;
    var sums = new HashMap<String, Double>();
    for (var position : positions)
      legs(position).forEach((key, value) -> sums.merge(key, value, Double::sum));
    for (var entry : sums.entrySet()) {
      var allowed = w.params().path("assets");
      boolean eligible = allowed.isEmpty();
      for (var item : allowed) eligible |= entry.getKey().equals(item.asText());
      double usd = entry.getValue();
      if (eligible
          && (usd >= w.threshold("upperThreshold") || usd <= w.threshold("lowerThreshold")))
        hit(out, entry.getKey(), usd, positions.get(0), "货币敞口 USD");
    }
  }

  private static void evaluateAccount(int type, RuleWindow w, MarketEvent account, List<Hit> out) {
    String login = account.login();
    double equity = account.number("equityUsd");
    switch (type) {
      case 13 -> {
        boolean test =
            account.data().path("isTest").asBoolean()
                || account
                    .text("group")
                    .toLowerCase(Locale.ROOT)
                    .matches(".*(?:^|[\\\\/_-])(test|testers|demo|managers?)(?:[\\\\/_-]|$).*");
        double balance = account.number("balance");
        if (balance < 0 && !(w.flag("ignoreTestAccounts") && test))
          hit(out, login, balance, account, "账户负余额");
      }
      case 20 -> {
        if (!(equity > 0 && equity >= w.threshold("minEquityUsd"))) break;
        var all =
            select(w.inventory(), r -> r.kind().equals("position") && r.login().equals(login));
        var notionals = new HashMap<String, Double>();
        group(all, MarketEvent::symbol)
            .forEach(
                (symbol, rows) ->
                    notionals.put(
                        symbol, Math.abs(sum(rows, r -> r.number("notionalUsd") * r.sign()))));
        double total = notionals.values().stream().mapToDouble(v -> v).sum();
        for (var pos :
            group(select(w.positions(), r -> r.login().equals(login)), MarketEvent::symbol)
                .entrySet()) {
          double share = notionals.get(pos.getKey()) / total;
          double ratio = account.number("marginUsd") * share / equity;
          if (ratio > w.threshold("marginRatioAbove") && share * 100 > w.threshold("shareAbovePct"))
            hit(out, login + "|" + pos.getKey(), ratio, account, "保证金集中度");
        }
      }
      case 21 -> {
        var start = w.event().time().minusSeconds((long) (w.threshold("windowHours") * 3600));
        var baseline =
            w.history().stream()
                .filter(
                    r ->
                        r.login().equals(login)
                            && r.kind().equals("account")
                            && !r.time().isAfter(start))
                .max(Comparator.comparing(MarketEvent::time));
        if (baseline.isEmpty()) break;
        var base = baseline.get();
        double own = base.number("equityUsd") - base.number("creditUsd");
        if (!(own > 0 && own >= w.threshold("minEquityUsd"))) break;
        double flow =
            sum(
                select(
                    w.history(),
                    r ->
                        r.kind().equals("balance")
                            && r.login().equals(login)
                            && !r.time().isBefore(start.minusSeconds(300))
                            && !Set.of(
                                    "credit",
                                    "correction",
                                    "negative_correction",
                                    "bonus",
                                    "charge",
                                    "dividend")
                                .contains(r.text("balanceKind"))
                            && !(r.number("amountUsd") > 0
                                && (!r.time().isAfter(base.time().plusSeconds(300))
                                    || !r.time().isBefore(w.event().time().minusSeconds(300))))),
                r -> r.number("amountUsd"));
        double drop = (own - (equity - account.number("creditUsd") - flow)) / own * 100;
        if (drop >= w.threshold("dropPctAbove")) hit(out, login, drop, account, "自有净值回撤 %");
      }
      case 23 -> {
        if (!maxed(w, account)) break;
        var rows = select(w.history(), r -> r.kind().equals("account") && r.login().equals(login));
        Instant since = account.time(), next = account.time();
        for (int i = rows.size() - 1; i >= 0; i--) {
          var r = rows.get(i);
          if (!maxed(w, r) || Duration.between(r.time(), next).getSeconds() >= 600) break;
          since = r.time();
          next = since;
        }
        long duration = Duration.between(since, w.event().time()).getSeconds();
        if (duration >= w.threshold("durationSec")) hit(out, login, duration, account, "低保证金持续秒数");
      }
      default -> {}
    }
  }

  private static boolean maxed(RuleWindow w, MarketEvent a) {
    double margin = a.number("marginUsd"), equity = a.number("equityUsd");
    return margin > 0
        && (equity <= 0
            || equity >= w.threshold("minEquityUsd")
                && (equity - margin) / equity * 100 < w.threshold("freeMarginPctBelow")
                && a.data().path("marginLevel").asDouble(equity / margin * 100)
                    < w.threshold("marginLevelBelowPct"));
  }
}
