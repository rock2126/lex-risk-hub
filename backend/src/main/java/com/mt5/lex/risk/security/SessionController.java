package com.mt5.lex.risk.security;

import jakarta.servlet.http.HttpSession;
import java.util.List;
import java.util.Map;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/session")
public record SessionController(ConsoleUsers users) {
  public record PasswordChange(String currentPassword, String newPassword) {}

  @PutMapping("/password")
  public void changePassword(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @RequestBody PasswordChange input,
      HttpSession session) {
    users.changePassword(actor, input.currentPassword(), input.newPassword());
    session.invalidate();
  }

  @GetMapping("/csrf")
  Map<String, String> csrf(CsrfToken csrf) {
    return Map.of("header", csrf.getHeaderName(), "token", csrf.getToken());
  }

  @GetMapping
  Map<String, Object> session(Authentication auth) {
    boolean editable =
        auth.getAuthorities().stream().anyMatch(a -> a.getAuthority().equals("ROLE_ADMIN"));
    List<String> permissions =
        auth.getAuthorities().stream()
            .map(a -> a.getAuthority())
            .filter(ConsolePermission::isKnown)
            .sorted()
            .toList();
    String role =
        auth.getAuthorities().stream()
            .map(a -> a.getAuthority())
            .filter(a -> a.startsWith("ROLE_") && !ConsolePermission.isKnown(a))
            .map(a -> a.substring("ROLE_".length()))
            .findFirst()
            .orElse(editable ? "ADMIN" : "");
    List<String> menus =
        auth.getPrincipal() instanceof ConsoleIdentity identity
            ? identity.menus()
            : ConsoleMenu.defaultMenusForGrants(editable ? "ADMIN" : "CUSTOM", permissions);
    return Map.of(
        "name",
        auth.getName(),
        "role",
        role,
        "editable",
        editable,
        "permissions",
        permissions,
        "menus",
        menus);
  }
}
