package com.mt5.lex.risk.security;

import java.util.List;
import java.util.Set;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/users")
public record UserController(ConsoleUsers users) {
  public record Create(
      String username,
      String password,
      String role,
      Boolean customAccess,
      Set<String> grants,
      Set<String> menus) {}

  public record Access(
      String role,
      Boolean enabled,
      Boolean customAccess,
      Set<String> grants,
      Set<String> menus,
      long revision) {}

  public record Password(String password, long revision) {}

  @GetMapping
  public List<ConsoleUsers.Summary> list() {
    return users.list();
  }

  @PostMapping
  public void create(@AuthenticationPrincipal ConsoleIdentity actor, @RequestBody Create input) {
    users.create(
        actor,
        input.username(),
        input.password(),
        input.role(),
        input.customAccess(),
        input.grants(),
        input.menus());
  }

  @PutMapping("/{id}/access")
  public void update(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @PathVariable long id,
      @RequestBody Access input) {
    users.updateAccess(
        actor,
        id,
        input.role(),
        input.enabled(),
        input.customAccess(),
        input.grants(),
        input.menus(),
        input.revision());
  }

  @PutMapping("/{id}/password")
  public void reset(
      @AuthenticationPrincipal ConsoleIdentity actor,
      @PathVariable long id,
      @RequestBody Password input) {
    users.resetPassword(actor, id, input.revision(), input.password());
  }
}
