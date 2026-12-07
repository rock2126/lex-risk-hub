package com.mt5.lex.risk;

/** Case-insensitive glob matching for broker symbols and groups. Only '*' and '?' are special. */
public final class SymbolMask {
  private SymbolMask() {}

  public static boolean matches(String value, String pattern) {
    int text = 0, mask = 0, star = -1, start = 0;
    while (text < value.length()) {
      if (mask < pattern.length() && pattern.charAt(mask) == '*') {
        star = mask++;
        start = text;
      } else if (mask < pattern.length()
          && (pattern.charAt(mask) == '?' || value.regionMatches(true, text, pattern, mask, 1))) {
        mask++;
        text++;
      } else if (star >= 0) {
        mask = star + 1;
        text = ++start;
      } else return false;
    }
    while (mask < pattern.length() && pattern.charAt(mask) == '*') mask++;
    return mask == pattern.length();
  }
}
