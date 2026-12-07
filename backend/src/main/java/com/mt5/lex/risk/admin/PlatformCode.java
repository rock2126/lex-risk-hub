package com.mt5.lex.risk.admin;

import java.util.Locale;
import java.util.regex.Pattern;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

final class PlatformCode {
  private static final Pattern IDENTIFIER = Pattern.compile("[A-Z][A-Z0-9_-]{0,15}");

  private PlatformCode() {}

  static String normalize(String value) {
    String code = value == null ? "" : value.strip().toUpperCase(Locale.ROOT);
    if (!IDENTIFIER.matcher(code).matches() || code.equals("MT4"))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid or retired platform code");
    return code;
  }
}
