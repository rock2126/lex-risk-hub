package com.mt5.lex.risk.security;

import jakarta.servlet.http.HttpSession;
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
    return Map.of(
        "name",
        auth.getName(),
        "editable",
        editable,
        "permissions",
        auth.getAuthorities().stream()
            .map(a -> a.getAuthority())
            .filter(p -> !p.startsWith("ROLE_"))
            .sorted()
            .toList());
  }
}
