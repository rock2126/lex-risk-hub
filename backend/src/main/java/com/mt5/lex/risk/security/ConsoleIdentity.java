package com.mt5.lex.risk.security;

import java.util.*;
import org.springframework.security.core.authority.AuthorityUtils;
import org.springframework.security.core.userdetails.User;

public final class ConsoleIdentity extends User {
  private static final long serialVersionUID = 2L;
  private final long id;
  private final long revision;
  private final List<String> menus;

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

  public List<String> menus() {
    return menus;
  }
}
