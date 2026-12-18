package com.mt5.lex.risk;

import com.mt5.lex.risk.security.CompanyVisibility;
import com.mt5.lex.risk.source.ProductCatalog;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** Mappings use directory paths and are evaluated in priority and ID order. */
@Repository
public class SymbolCategories {
  public record Mapping(
      long id, long revision, String pattern, String category, int priority, String updatedAt) {}

  public record Rules(List<Mapping> mappings, Map<String, String> symbols) {
    public static final Rules EMPTY = new Rules(List.of(), Map.of());

    public Optional<Mapping> match(String symbol) {
      return mappings.stream()
          .filter(row -> row.category() != null && SymbolMask.matches(symbol, row.pattern()))
          .findFirst();
    }

    public String directoryCategory(String symbol) {
      return symbols.get(symbol.toUpperCase(Locale.ROOT));
    }
  }

  private record Source(long id, String intake, long revision) {}

  private final JdbcTemplate jdbc;
  private final ProductCatalog products;

  public SymbolCategories(JdbcTemplate jdbc, ProductCatalog products) {
    this.jdbc = jdbc;
    this.products = products;
  }

  // A symbol common to multiple catalogs has a mode-wide category only when all agree.
  // Keep uncategorized/conflicting symbols in the index so legacy masks cannot infer from a subset.
  private static final class Directory {
    final Set<String> quoteSymbols = new HashSet<>();
    boolean complete = true;
    final SortedSet<String> paths = new TreeSet<>();
    final Map<String, String> symbols = new HashMap<>();
    final Map<String, String> sourceSymbols = new HashMap<>();

    void add(ProductCatalog.Product product, boolean currentSource, boolean quoteOnly) {
      String path = Objects.toString(product.category(), "");
      int end = -1;
      while ((end = path.indexOf('\\', end + 1)) >= 0) {
        if (end > 0) paths.add(path.substring(0, end));
      }
      if (!path.isBlank()) paths.add(path);
      if (product.symbol() == null || product.symbol().isBlank()) return;
      String symbol = product.symbol().toUpperCase(Locale.ROOT);
      String category = path.isBlank() ? "" : path;
      if (!quoteOnly || !category.isEmpty()) symbols.merge(symbol, category, Directory::agree);
      else quoteSymbols.add(symbol);
      if (currentSource) sourceSymbols.merge(symbol, category, Directory::agree);
    }

    private static String agree(String first, String next) {
      return first.equals(next) ? first : "";
    }

    String canonical(String name) {
      if (paths.contains(name)) return name;
      String result = null;
      for (String path : paths) {
        if (!path.equalsIgnoreCase(name)) continue;
        if (result != null) return null;
        result = path;
      }
      return result;
    }

    String infer(String pattern) {
      if (!complete) return null;
      String result = null;
      for (var entry : symbols.entrySet()) {
        if (!SymbolMask.matches(entry.getKey(), pattern)) continue;
        String path = entry.getValue();
        if (path.isEmpty() || result != null && !result.equals(path)) return null;
        result = path;
      }
      return result;
    }
  }

  private Directory directory(String workspace, Long source) {
    boolean engine = source != null;
    var sources =
        jdbc.query(
            "SELECT id,intake,revision FROM risk_source WHERE mode=? AND active=TRUE"
                + (engine ? "" : CompanyVisibility.current().source("id"))
                + " ORDER BY id",
            (rs, i) -> new Source(rs.getLong(1), rs.getString(2), rs.getLong(3)),
            workspace);
    var directory = new Directory();
    for (var item : sources) {
      var catalog = products.categoryProducts(item.id(), workspace, item.intake(), item.revision(), engine);
      if (catalog.isEmpty()) {
        directory.complete = false;
        continue;
      }
      for (var product : catalog.get())
        directory.add(product, engine && source == item.id(), "mt5-quotes".equals(item.intake()));
    }
    directory.quoteSymbols.forEach(symbol -> directory.symbols.putIfAbsent(symbol, ""));
    return directory;
  }

  public List<String> options(String workspace) {
    return List.copyOf(directory(workspace, null).paths);
  }

  public String canonical(String workspace, String name) {
    return directory(workspace, null).canonical(name);
  }

  public Rules forMode(String workspace) {
    return read(workspace, null);
  }

  public Rules forSource(long source) {
    String workspace =
        jdbc.queryForObject("SELECT mode FROM risk_source WHERE id=?", String.class, source);
    return read(workspace, source);
  }

  private Rules read(String workspace, Long source) {
    var directory = directory(workspace, source);
    var rows =
        jdbc.query(
            """
SELECT id,revision,config->>'$.pattern',config->>'$.category',
       CAST(config->>'$.priority' AS SIGNED) AS priority,
       COALESCE(DATE_FORMAT(changed_at,'%Y-%m-%dT%H:%i:%s.%fZ'),config->>'$.updatedAt'),
       COALESCE(config->>'$.catalogSelection','false')
FROM risk_setting WHERE kind='category' AND data_mode=? ORDER BY priority,id
""",
            (rs, i) -> {
              String pattern = rs.getString(3);
              String category = directory.canonical(rs.getString(4));
              // Older virtual names are recoverable only from a unique real match. An explicit
              // selection that disappeared must be reselected, not silently assigned elsewhere.
              if (category == null && !"true".equals(rs.getString(7)))
                category = directory.infer(pattern);
              return new Mapping(
                  rs.getLong(1), rs.getLong(2), pattern, category, rs.getInt(5), rs.getString(6));
            },
            workspace);
    Map<String, String> symbols = source == null ? directory.symbols : directory.sourceSymbols;
    symbols.values().removeIf(String::isEmpty);
    return new Rules(rows, source == null && !directory.complete ? Map.of() : symbols);
  }
}
