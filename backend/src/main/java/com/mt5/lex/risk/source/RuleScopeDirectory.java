package com.mt5.lex.risk.source;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;
import com.mt5.lex.risk.DataMode;
import java.io.IOException;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

/** Source-specific choices for the rule editor. Users may also enter masks or future symbols. */
@RestController
@RequestMapping("/api/rules")
public class RuleScopeDirectory {
  public record Group(String name, String currency) {}

  public record Directory(
      List<Group> groups,
      List<String> currencies,
      List<String> symbols,
      Map<String, String> symbolCategories) {}

  record DemoGroups(List<Group> groups, List<String> currencies) {}

  private record CachedDirectory(Directory directory, long revision, Instant expiresAt) {}

  private final Map<Long, CachedDirectory> nativeChoices = new ConcurrentHashMap<>();
  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final Mt5SnapshotDatabase mt5;
  private final ProductCatalog products;
  private final Map<Long, DemoGroups> demo;

  public RuleScopeDirectory(
      JdbcTemplate jdbc,
      DataMode mode,
      Mt5SnapshotDatabase mt5,
      ProductCatalog products,
      ObjectMapper mapper)
      throws IOException {
    this.jdbc = jdbc;
    this.mode = mode;
    this.mt5 = mt5;
    this.products = products;
    try (var input = new ClassPathResource("demo-rule-scope.json").getInputStream()) {
      demo = mapper.readValue(input, new TypeReference<>() {});
    }
  }

  @GetMapping("/scope-options")
  public Directory options(@RequestParam long source) {
    mode.requireSource(source);
    if (mode.name().equals("LIVE") && source == 103) {
      // Opening several rule editors shares one short-lived broker catalog read per source.
      long revision = mt5.catalogRevision();
      return nativeChoices
          .compute(
              source,
              (id, cached) -> {
                if (cached != null && cached.revision() == revision
                    && Instant.now().isBefore(cached.expiresAt())) return cached;
                var directory = load(id);
                return new CachedDirectory(directory, revision, Instant.now().plusSeconds(30));
              })
          .directory();
    }
    return load(source);
  }

  private Directory load(long source) {
    var catalog = products.read(source);
    var symbols =
        catalog.products().stream().map(ProductCatalog.Product::symbol).distinct().toList();
    var categories = new LinkedHashMap<String, String>();
    for (var product : catalog.products())
      if (product.category() != null && !product.category().isBlank())
        categories.put(product.symbol(), product.category());
    if (mode.name().equals("DEMO") && demo.containsKey(source)) {
      var captured = demo.get(source);
      return new Directory(captured.groups(), captured.currencies(), symbols, categories);
    }
    List<Group> groups;
    if (source == 103 && mt5.configured()) {
      groups =
          mt5.read(
              conn ->
                  TradingDatabase.rows(
                          conn,
                          "SELECT `Group` name,Currency currency FROM mt5_groups ORDER BY `Group`")
                      .stream()
                      .map(row -> new Group((String) row.get("name"), (String) row.get("currency")))
                      .toList());
    } else {
      groups =
          jdbc.query(
              """
              SELECT DISTINCT payload->>'$.group' AS name,payload->>'$.currency' AS currency
              FROM engine_inventory WHERE source_id=? AND kind='account' ORDER BY name,currency
              """,
              (rs, i) -> new Group(rs.getString(1), rs.getString(2)),
              source);
    }
    return fromGroups(groups, symbols, categories);
  }

  private static Directory fromGroups(
      List<Group> rows, List<String> symbols, Map<String, String> categories) {
    var currencies =
        rows.stream()
            .map(Group::currency)
            .filter(c -> c != null && !c.isBlank())
            .distinct()
            .sorted()
            .toList();
    var groups = rows.stream().filter(g -> g.name() != null && !g.name().isBlank()).toList();
    return new Directory(groups, currencies, symbols, categories);
  }
}
