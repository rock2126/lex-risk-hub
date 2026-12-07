package com.mt5.lex.risk.engine;

import static com.mt5.lex.risk.engine.RuleWindow.*;

import java.util.*;
import java.util.stream.Collectors;

final class CrossAccountRules {
  static List<Hit> evaluate(int type, RuleWindow w) {
    List<Hit> out = new ArrayList<>();
    switch (type) {
      case 22 -> {
        var opens =
            select(w.recent(w.scopedHistory(), w.threshold("windowSec")), MarketEvent::open);
        group(opens, e -> fold(e.symbol(), w) + "|" + e.text("side"))
            .forEach(
                (key, rows) -> {
                  long accounts = rows.stream().map(MarketEvent::login).distinct().count();
                  double lots = sum(rows, MarketEvent::standardLots);
                  if (accounts >= w.threshold("minClients") && lots > w.threshold("minTotalLots"))
                    hit(out, key, lots, rows.get(0), "多账户同期同向交易");
                });
      }
      case 66, 69 -> linked(type, w, out);
      case 77 -> baskets(w, out);
      case 79 -> slippage(w, out);
      default -> {}
    }
    return out;
  }

  private static String fold(String symbol, RuleWindow w) {
    for (var suffix : w.params().path("foldSuffixes")) {
      String tail = "." + suffix.asText().replaceFirst("^\\.", "");
      if (symbol.toLowerCase(Locale.ROOT).endsWith(tail.toLowerCase(Locale.ROOT)))
        return symbol.substring(0, symbol.length() - tail.length());
    }
    return symbol;
  }

  private static void linked(int type, RuleWindow w, List<Hit> out) {
    var identities = new HashMap<String, List<MarketEvent>>();
    for (var account : w.accounts()) {
      for (String field : List.of("email", "idNumber")) {
        String digest = account.text(field + "Hash");
        if (!digest.isEmpty()) {
          if (account.number(field + "Length") >= w.threshold("minKeyLength"))
            identities
                .computeIfAbsent(field + ":hash:" + digest, k -> new ArrayList<>())
                .add(account);
          continue;
        }
        String value = account.text(field).replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
        if (value.length() < w.threshold("minKeyLength")
            || value.contains("*")
            || field.equals("email") && !value.contains("@")) continue;
        identities.computeIfAbsent(field + ":" + value, k -> new ArrayList<>()).add(account);
      }
    }
    var emitted = new HashSet<String>();
    for (var members : identities.values()) {
      if (members.size() < 2 || members.size() > w.threshold("maxGroupSize")) continue;
      var logins =
          members.stream()
              .filter(a -> type != 69 || a.number("creditUsd") > w.threshold("minCreditUsd"))
              .map(MarketEvent::login)
              .collect(Collectors.toCollection(TreeSet::new));
      group(select(w.positions(), p -> logins.contains(p.login())), MarketEvent::symbol)
          .forEach(
              (symbol, rows) -> {
                double[] nets =
                    group(rows, MarketEvent::login).values().stream()
                        .mapToDouble(positions -> sum(positions, r -> r.standardLots() * r.sign()))
                        .toArray();
                double min = w.threshold("minLotsEach");
                if (Arrays.stream(nets).noneMatch(n -> n >= min)
                    || Arrays.stream(nets).noneMatch(n -> n <= -min)) return;
                double longs = Arrays.stream(nets).filter(n -> n > 0).sum(),
                    shorts = -Arrays.stream(nets).filter(n -> n < 0).sum();
                double mismatch = Math.abs(longs - shorts) / Math.max(longs, shorts) * 100;
                String key = String.join(",", logins) + "|" + symbol;
                if ((type == 69 || mismatch <= w.threshold("netTolerancePct")) && emitted.add(key))
                  hit(out, key, mismatch, rows.get(0), "关联账户反向持仓");
              });
    }
  }

  private static void baskets(RuleWindow w, List<Hit> out) {
    var window = w.recent(w.scopedHistory(), w.threshold("windowHours") * 3600);
    for (var account : w.accounts()) {
      var rows = select(window, r -> r.login().equals(account.login()));
      var exits = group(select(rows, r -> r.kind().equals("close")), r -> r.text("positionId"));
      Set<String> active =
          select(w.positions(), r -> r.login().equals(account.login())).stream()
              .map(r -> r.text("positionId"))
              .collect(Collectors.toSet());
      Set<String> used = new HashSet<>();
      for (var spec : w.params().path("symbolSets")) {
        Set<String> symbols =
            Arrays.stream(spec.asText().split("\\+"))
                .map(String::trim)
                .map(PortfolioRules::core)
                .map(String::toUpperCase)
                .collect(Collectors.toSet());
        var opens =
            select(
                rows,
                r ->
                    r.open()
                        && r.number("priceOpen") > 0
                        && symbols.contains(
                            PortfolioRules.core(r.symbol()).toUpperCase(Locale.ROOT))
                        && !used.contains(r.id()));
        int baskets = 0, wins = 0;
        for (int start = 0; start < opens.size(); ) {
          long first = opens.get(start).time().getEpochSecond();
          int end = start + 1;
          while (end < opens.size()
              && (opens.get(end).time().getEpochSecond() - first) * 1000
                  <= w.threshold("maxSpreadMs")) end++;
          var basket = opens.subList(start, end);
          start = end;
          if (basket.stream().map(r -> PortfolioRules.core(r.symbol())).distinct().count()
                  < w.threshold("minSymbols")
              || basket.stream().map(MarketEvent::sign).distinct().count() < 2) continue;
          double profit = 0;
          boolean complete = true;
          Map<String, Double> legs = new HashMap<>();
          for (var open : basket) {
            var fills = exits.getOrDefault(open.text("positionId"), List.of());
            if (active.contains(open.text("positionId"))
                || sum(fills, MarketEvent::lots) < open.lots()
                || fills.stream()
                    .anyMatch(f -> !(f.number("priceOpen") > 0 && f.number("priceClose") > 0))) {
              complete = false;
              break;
            }
            profit += sum(fills, r -> r.number("netProfitUsd"));
            PortfolioRules.legs(open).forEach((k, v) -> legs.merge(k, v, Double::sum));
          }
          double gross = sum(basket, r -> r.number("notionalUsd"));
          double mismatch = legs.values().stream().mapToDouble(Math::abs).sum() / 2 / gross * 100;
          if (!complete
              || !Double.isFinite(profit)
              || !(gross > 0 && mismatch <= w.threshold("netTolerancePct"))) continue;
          baskets++;
          if (profit > 0) wins++;
          basket.forEach(r -> used.add(r.id()));
        }
        if (baskets >= w.threshold("minBaskets")
            && wins * 100d / baskets > w.threshold("winRateAbovePct"))
          hit(out, account.login() + "|" + spec.asText(), baskets, account, "合成套利篮子");
      }
    }
  }

  private static void slippage(RuleWindow w, List<Hit> out) {
    var executions =
        select(
            w.recent(w.history(), w.threshold("windowDays") * 86400),
            r ->
                (r.open() || r.kind().equals("close"))
                    && Double.isFinite(r.number("requestedPrice")));
    var scoped = select(executions, r -> RuleScope.matches(w.config(), r, false));
    group(scoped, r -> r.login() + "|" + r.symbol())
        .forEach(
            (dimension, rows) -> {
              int valid = 0, favourable = 0;
              for (var r : rows) {
                if (!(r.number("point") > 0)) continue;
                var peers =
                    select(
                        executions,
                        p ->
                            !p.login().equals(r.login())
                                && p.symbol().equals(r.symbol())
                                && p.time()
                                    .toString()
                                    .substring(0, 10)
                                    .equals(r.time().toString().substring(0, 10)));
                var same = select(peers, p -> p.text("group").equals(r.text("group")));
                if (same.stream().map(MarketEvent::login).distinct().count()
                    >= w.threshold("minPeerAccounts")) peers = same;
                double[] slips =
                    peers.stream()
                        .mapToDouble(p -> slip(p, r.number("point")))
                        .filter(Double::isFinite)
                        .sorted()
                        .toArray();
                if (slips.length == 0) continue;
                double median = (slips[(slips.length - 1) / 2] + slips[slips.length / 2]) / 2;
                double difference = slip(r, r.number("point")) - median;
                if (!Double.isFinite(difference) || difference == 0) continue;
                valid++;
                if (difference > 0) favourable++;
              }
              double rate = favourable * 100d / valid;
              if (valid > w.threshold("minFills") && rate > w.threshold("favourableRateAbovePct"))
                hit(out, dimension, rate, rows.get(0), "相对同品种账户的有利滑点率 %");
            });
  }

  private static double slip(MarketEvent r, double point) {
    double price = r.number(r.kind().equals("close") ? "priceClose" : "priceOpen");
    int sign = r.data().path("executionSide").asText(r.text("side")).equals("buy") ? 1 : -1;
    return sign * (r.number("requestedPrice") - price) / point;
  }
}
