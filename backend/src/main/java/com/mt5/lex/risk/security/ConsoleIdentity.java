package com.mt5.lex.risk.security;

import java.util.*;
import org.springframework.security.core.authority.AuthorityUtils;
import org.springframework.security.core.userdetails.User;

public final class ConsoleIdentity extends User {
  private static final long serialVersionUID = 1L;
  private final long id;
  private final long revision;
  private final List<String> menus;
  private final boolean currentAuthorization;

  ConsoleIdentity(
      long id,
      String username,
      String hash,
      String role,
      boolean enabled,
      long revision,
      List<String> effectiveGrants,
      List<String> menus) {
    super(username, hash, enabled, true, true, true, authorities(role, effectiveGrants));
    this.id = id;
    this.revision = revision;
    this.menus = List.copyOf(menus);
    this.currentAuthorization = true;
  }

  private static List<org.springframework.security.core.GrantedAuthority> authorities(
      String role, List<String> effectiveGrants) {
    var values = new ArrayList<>(effectiveGrants);
    values.add("ROLE_" + role);
    return AuthorityUtils.createAuthorityList(values);
  }

  public long id() {
    return id;
  }

  public long revision() {
    return revision;
  }

  boolean currentAuthorization() {
    return currentAuthorization;
  }

  public List<String> menus() {
    if (menus != null) return menus;
    var authorities = getAuthorities().stream()
        .map(org.springframework.security.core.GrantedAuthority::getAuthority)
        .toList();
    String role = authorities.contains("ROLE_ADMIN") ? "ADMIN" : "CUSTOM";
    return ConsoleMenu.defaultMenusForGrants(role, authorities);
  }
}
