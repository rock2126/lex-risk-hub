package com.mt5.lex.risk.security;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.server.PathContainer.PathSegment;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;
import org.springframework.web.util.ServletRequestPathUtils;

/** REPORT_READ and SETTING_READ are shared by several independently assignable menus. */
@Configuration(proxyBeanMethods = false)
class ReportAccess implements WebMvcConfigurer, HandlerInterceptor {
  @Override
  public void addInterceptors(InterceptorRegistry registry) {
    registry.addInterceptor(this)
        .addPathPatterns("/api/reports/**", "/api/mt5/**", "/api/analysis/**",
            "/api/routing-rules/**", "/api/liquidity/**", "/api/exposure-limits/**",
            "/api/settings/**");
  }

  @Override
  public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
    var auth = SecurityContextHolder.getContext().getAuthentication();
    if (auth != null && auth.getPrincipal() instanceof ConsoleIdentity identity) {
      if ("ADMIN".equals(identity.role())) return true;
      // Match the same decoded segments Spring used, including paths with escaped characters.
      String path = ServletRequestPathUtils.getParsedRequestPath(request)
          .pathWithinApplication().elements().stream()
          .filter(PathSegment.class::isInstance)
          .map(PathSegment.class::cast)
          .map(PathSegment::valueToMatch)
          .skip(1) // /api
          .collect(Collectors.joining("/"));
      if (allows(Set.copyOf(identity.menus()), path, request)) return true;
    }
    response.setStatus(HttpServletResponse.SC_FORBIDDEN);
    return false;
  }

  static boolean allows(Set<String> menus, String path, HttpServletRequest request) {
    String[] parts = path.split("/");
    String second = parts.length > 1 ? parts[1] : "";
    return switch (parts[0]) {
      case "settings" -> menus.contains("profile".equals(second) ? "group-profiles" : "category");
      case "liquidity" -> menus.contains("liquidity")
          || "GET".equals(request.getMethod()) && any(menus, "hub-risk", "hub-nop");
      case "exposure-limits" -> menus.contains("hub-symrisk");
      case "routing-rules" -> menus.contains("hub-abadmin");
      case "analysis" -> switch (second) {
        case "markout" -> menus.contains("hub-account");
        case "trades" -> {
          String book = single(request, "book", "closed");
          yield "open".equals(book) && menus.contains("hub-open")
              || "closed".equals(book) && menus.contains("hub-report");
        }
        default -> false;
      };
      case "mt5" -> live(menus, path, second, request);
      case "reports" -> reports(menus, path, second, request);
      default -> false;
    };
  }

  private static boolean reports(Set<String> menus, String path, String dataset,
      HttpServletRequest request) {
    if (path.equals("reports")) return true; // The catalog is filtered to the granted datasets.
    if (dataset.equals("trading-accounts")) return menus.contains("accounts");
    if (dataset.equals("scope-options")) return any(menus, "hub-risk", "hub-currency", "hub-daily");
    if (dataset.equals("dealer-capture")) {
      String name = single(request, "name", "");
      if (name.startsWith("country-") || name.equals("value-by-country"))
        return menus.contains("hub-country");
      if (name.equals("symbol-pnl")) return menus.contains("hub-sympnl");
      return menus.contains("hub-abadmin") && (name.startsWith("ab-") || name.equals("lp-alert-thresholds"));
    }
    if (menus.contains(dataset)) return true;
    return switch (path) {
      case "reports/hub-balance/options" -> any(menus, "hub-risk", "hub-open", "hub-report",
          "hub-currency", "hub-daily", "hub-symrisk", "hub-nop", "hub-country", "hub-sympnl",
          "hub-recent", "hub-abadmin");
      case "reports/hub-clients/periods" -> any(menus, "hub-country", "hub-sympnl", "hub-recent", "hub-abadmin");
      case "reports/hub-clients/periods/report-facts" -> any(menus, "hub-country", "hub-sympnl", "hub-recent");
      case "reports/hub-currency/currency-scoped" -> menus.contains("hub-risk");
      // Client lookup opens a single account's journal, never the unrestricted report or export.
      case "reports/hub-report/positions", "reports/hub-balance/rows" ->
          menus.contains("hub-account") && oneAccount(request)
              && !single(request, "server", "").isBlank()
              && "demo".equalsIgnoreCase(single(request, "mode", "demo"));
      default -> false;
    };
  }

  private static boolean live(Set<String> menus, String path, String kind, HttpServletRequest request) {
    if (kind.equals("dealer") || kind.equals("country-analysis")) {
      return switch (path) {
        case "mt5/country-analysis/options" -> any(menus, "hub-risk", "hub-daily", "hub-open",
            "hub-report", "hub-eodpos", "hub-currency", "hub-country", "hub-clients",
            "hub-account", "hub-sympnl", "hub-recent", "hub-abadmin");
        case "mt5/country-analysis/facts" -> menus.contains("hub-country");
        case "mt5/dealer/search" -> menus.contains("hub-account");
        case "mt5/dealer/accounts" -> menus.contains("hub-risk");
        case "mt5/dealer/cash" -> any(menus, "hub-risk", "hub-daily");
        case "mt5/dealer/positions" -> any(menus, "hub-open", "hub-risk", "hub-currency",
            "hub-nop", "hub-symrisk");
        case "mt5/dealer/fills" -> any(menus, "hub-risk", "hub-daily", "hub-symrisk",
            "hub-clients", "hub-sympnl", "hub-recent") || menus.contains("hub-account") && oneAccount(request);
        case "mt5/dealer/eod" -> menus.contains("hub-eodpos");
        case "mt5/dealer/closed-report" -> menus.contains("hub-report");
        case "mt5/dealer/gateway-fills", "mt5/dealer/reconciliation" -> menus.contains("hub-abadmin");
        default -> false;
      };
    }
    if (menus.contains("hub-account") && oneAccount(request)
        && Set.of("accounts", "positions", "deals", "clients").contains(kind)) return true;
    return switch (kind) {
      case "orders" -> menus.contains("mt5-orders");
      case "deals" -> menus.contains("mt5-deals");
      case "accounts" -> menus.contains("accounts");
      case "groups" -> menus.contains("hub-risk");
      case "positions" -> menus.contains("hub-open");
      case "closed" -> menus.contains("hub-report");
      case "symbols" -> menus.contains("products");
      case "exposure" -> any(menus, "hub-symrisk", "hub-nop");
      case "currencies" -> menus.contains("hub-currency");
      case "eod" -> menus.contains("hub-eodpos");
      case "clients" -> any(menus, "hub-clients", "hub-recent");
      case "country" -> menus.contains("hub-country");
      case "daily" -> menus.contains("hub-daily");
      case "cash" -> menus.contains("hub-balance");
      case "pnl", "company-pnl" -> menus.contains("hub-sympnl");
      default -> false;
    };
  }

  private static boolean oneAccount(HttpServletRequest request) {
    return single(request, "login", "").matches("[0-9]{1,20}");
  }

  private static String single(HttpServletRequest request, String name, String fallback) {
    var values = request.getParameterValues(name);
    return values == null ? fallback : values.length == 1 ? values[0] : "";
  }

  private static boolean any(Set<String> menus, String... options) {
    for (String option : options) if (menus.contains(option)) return true;
    return false;
  }
}
