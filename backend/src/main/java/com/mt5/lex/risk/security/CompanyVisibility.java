package com.mt5.lex.risk.security;

import org.springframework.security.core.context.SecurityContextHolder;

/**
 * Visibility follows current company ownership and entitlements, including on an open event stream.
 */
public final class CompanyVisibility {
  private final Long userId;

  private CompanyVisibility(ConsoleIdentity identity) {
    boolean scoped =
        identity.getAuthorities().stream()
            .anyMatch(a -> a.getAuthority().equals("ROLE_COMPANY_READER"));
    userId = scoped ? identity.id() : null;
  }

  public static CompanyVisibility of(ConsoleIdentity identity) {
    return new CompanyVisibility(identity);
  }

  public static CompanyVisibility current() {
    return of(
        (ConsoleIdentity) SecurityContextHolder.getContext().getAuthentication().getPrincipal());
  }

  public String source(String column) {
    return userId == null
        ? ""
        : " AND "
            + column
            + " IN (SELECT source_id FROM visible_company_source WHERE user_id="
            + userId
            + ")";
  }

  public String rules() {
    return userId == null
        ? ""
        : " AND (source_id,rule_type) IN (SELECT source_id,rule_type FROM visible_company_rule_type"
              + " WHERE user_id="
            + userId
            + ")";
  }
}
