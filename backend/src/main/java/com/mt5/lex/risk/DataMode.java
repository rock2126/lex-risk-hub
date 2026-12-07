package com.mt5.lex.risk;

import com.mt5.lex.risk.security.CompanyVisibility;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Locale;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.context.annotation.RequestScope;
import org.springframework.web.server.ResponseStatusException;

/** Each request explicitly names its workspace, including browser tabs and event streams. */
@Component
@RequestScope
public class DataMode {
  private final String name;
  private final JdbcTemplate jdbc;

  public DataMode(HttpServletRequest request, JdbcTemplate jdbc) {
    this.jdbc = jdbc;
    String value = request.getParameter("mode");
    name = value == null ? "DEMO" : value.toUpperCase(Locale.ROOT);
    if (!name.equals("DEMO") && !name.equals("LIVE")) {
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown data mode");
    }
  }

  public String name() {
    return name;
  }

  public void require(String expected) {
    if (!name.equals(expected)) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
  }

  public void requireSource(long id) {
    if (jdbc.queryForObject(
            "SELECT COUNT(*) FROM risk_source WHERE id=? AND mode=?"
                + CompanyVisibility.current().source("id"),
            Integer.class,
            id,
            name)
        == 0)
      throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Source unavailable in this mode");
  }
}
