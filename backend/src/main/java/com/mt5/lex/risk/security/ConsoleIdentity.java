package com.mt5.lex.risk.security;

import java.util.*;
import org.springframework.security.core.authority.AuthorityUtils;
import org.springframework.security.core.userdetails.User;

public final class ConsoleIdentity extends User {
  private static final long serialVersionUID = 1L;
  private final long id;
  private final long revision;
  private final String role;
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
    this.role = role;
    this.menus = List.copyOf(menus);
    this.currentAuthorization = true;
  }

  private static List<org.springframework.security.core.GrantedAuthority> authorities(
      String role, List<String> effectiveGrants) {
    var values = new ArrayList<>(effectiveGrants);
    // A legacy role named READ or WRITE must never confer the role-management permission.
    if (!ConsolePermission.isKnown("ROLE_" + role)) values.add("ROLE_" + role);
    return AuthorityUtils.createAuthorityList(values);
  }

  public long id() {
    return id;
  }

  public long revision() {
    return revision;
  }

  boolean currentAuthorization() {
    return currentAuthorization && role != null;
  }

  public String role() {
    return role;
  }

  boolean mayDelegate(Collection<String> grants, Collection<String> visibleMenus) {
    if ("ADMIN".equals(role)) return true;
    return menus().containsAll(visibleMenus)
        && getAuthorities().stream()
            .map(org.springframework.security.core.GrantedAuthority::getAuthority)
            .collect(java.util.stream.Collectors.toSet())
            .containsAll(grants);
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
