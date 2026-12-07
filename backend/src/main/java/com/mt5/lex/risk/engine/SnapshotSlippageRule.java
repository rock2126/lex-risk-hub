package com.mt5.lex.risk.engine;

import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.mt5.lex.risk.source.SnapshotSlippage.Bin;
import java.time.LocalDate;
import java.util.*;
import org.slf4j.LoggerFactory;

final class SnapshotSlippageRule {
  private record Bucket(LocalDate day, String symbol, String group) {}

  private static class Population {
    final TreeMap<Long, Long> frequencies = new TreeMap<>();
    final Map<String, Map<Long, Long>> accounts = new HashMap<>();
    long total;

    void add(Bin b) {
      total += b.fills();
      frequencies.merge(b.points(), b.fills(), Long::sum);
      accounts
          .computeIfAbsent(b.login(), k -> new HashMap<>())
          .merge(b.points(), b.fills(), Long::sum);
    }

    OptionalDouble peerMedian(String login) {
      var own = accounts.get(login);
      long peers = total - own.values().stream().mapToLong(Long::longValue).sum();
      if (peers == 0) return OptionalDouble.empty();
      long count = 0, lower = 0;
      for (var e : frequencies.entrySet()) {
        long next = count + e.getValue() - own.getOrDefault(e.getKey(), 0L);
        if (count <= (peers - 1) / 2 && next > (peers - 1) / 2) lower = e.getKey();
        if (next > peers / 2) return OptionalDouble.of((lower + (double) e.getKey()) / 2);
        count = next;
      }
      throw new IllegalStateException("Invalid peer population");
    }
  }

  private static class Counts {
    long better, worse, tied, missingPrice, noPeers, group, all;
  }

  static List<RuleWindow.Hit> evaluate(RuleWindow w, List<Bin> bins, Map<String, String> paths) {
    var populations = new HashMap<Bucket, Population>();
    for (var b : bins)
      if (b.points() != null) {
        for (var bucket :
            List.of(
                new Bucket(b.day(), b.symbol(), null), new Bucket(b.day(), b.symbol(), b.group())))
          populations.computeIfAbsent(bucket, k -> new Population()).add(b);
      }
    var counts = new TreeMap<String, Counts>();
    var medians = new HashMap<Bucket, Map<String, OptionalDouble>>();
    for (var b : bins) {
      if (!RuleScope.matches(b.login(), w.config().path("scopeLogins"), true)
          || !RuleScope.matches(b.group(), w.config().path("scopeGroups"), false)
          || !RuleScope.matches(b.currency(), w.config().path("scopeCurrencies"), true)
          || !RuleScope.matches(
              b.symbol(),
              w.config().path("scopeSymbols"),
              false,
              paths.getOrDefault(b.symbol(), ""))) continue;
      var c = counts.computeIfAbsent(b.login(), k -> new Counts());
      if (b.points() == null) {
        c.missingPrice += b.fills();
        continue;
      }
      var key = new Bucket(b.day(), b.symbol(), b.group());
      var same = populations.get(key);
      boolean useGroup =
          !b.group().isEmpty()
              && same.accounts.size() >= Math.max(2, w.threshold("minPeerAccounts"));
      if (!useGroup) key = new Bucket(b.day(), b.symbol(), null);
      var population = populations.get(key);
      var median =
          medians
              .computeIfAbsent(key, k -> new HashMap<>())
              .computeIfAbsent(b.login(), population::peerMedian);
      if (median.isEmpty()) {
        c.noPeers += b.fills();
        continue;
      }
      if (useGroup) c.group += b.fills();
      else c.all += b.fills();
      if (b.points() > median.getAsDouble()) c.better += b.fills();
      else if (b.points() < median.getAsDouble()) c.worse += b.fills();
      else c.tied += b.fills();
    }
    var hits = new ArrayList<RuleWindow.Hit>();
    long valid = 0, missing = 0, noPeers = 0, tied = 0, max = 0;
    for (var e : counts.entrySet()) {
      var c = e.getValue();
      long slipped = c.better + c.worse;
      valid += slipped;
      missing += c.missingPrice;
      noPeers += c.noPeers;
      tied += c.tied;
      max = Math.max(max, slipped);
      double rate = c.better * 100d / slipped;
      if (slipped > w.threshold("minFills") && rate > w.threshold("favourableRateAbovePct")) {
        var data =
            JsonNodeFactory.instance
                .objectNode()
                .put("kind", "account")
                .put("eventId", "slippage:" + e.getKey())
                .put("login", e.getKey())
                .put("timeUtc", w.event().time().toString())
                .put("priceBasis", "MT5_ORDER_PRICE")
                .put("better", c.better)
                .put("worse", c.worse)
                .put("tied", c.tied)
                .put("missingPrice", c.missingPrice)
                .put("noPeers", c.noPeers)
                .put("groupBaseline", c.group)
                .put("allGroupsBaseline", c.all);
        hits.add(new RuleWindow.Hit(e.getKey(), rate, MarketEvent.from(data), "相对其他账户的有利滑点率 %"));
      }
    }
    LoggerFactory.getLogger(SnapshotSlippageRule.class)
        .info(
            "Snapshot slippage at {} accounts={} deviating={} tied={} noPeers={} missingPrice={}"
                + " maxPerAccount={} hits={}",
            w.event().time(),
            counts.size(),
            valid,
            tied,
            noPeers,
            missing,
            max,
            hits.size());
    return hits;
  }
}
