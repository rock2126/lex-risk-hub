package com.mt5.lex.risk.security;

import org.springframework.security.core.authority.AuthorityUtils;
import org.springframework.security.core.userdetails.User;

public final class ConsoleIdentity extends User {
  private static final long serialVersionUID = 1L;
  private final long id;
  private final long revision;

  ConsoleIdentity(
      long id,
      String username,
      String hash,
      String role,
      boolean enabled,
      long revision,
      String permissions) {
    super(username, hash, enabled, true, true, true, authorities(role, permissions));
    this.id = id;
    this.revision = revision;
  }

  private static java.util.List<org.springframework.security.core.GrantedAuthority> authorities(
      String role, String permissions) {
    var values =
        new java.util.ArrayList<>(
            ConsolePermission.grants(
                role,
                permissions == null
                    ? java.util.List.of()
                    : java.util.List.of(permissions.split(","))));
    values.add("ROLE_" + role);
    return AuthorityUtils.createAuthorityList(values);
  }

  public long id() {
    return id;
  }

  public long revision() {
    return revision;
  }
}
