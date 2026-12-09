package com.mt5.lex.risk;

import java.time.LocalDate;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/audit")
public record AuditController(NamedParameterJdbcTemplate jdbc, DataMode mode) {
  @GetMapping
  public List<Map<String, Object>> page(
      @RequestParam(defaultValue = "1") int page,
      @RequestParam(defaultValue = "") String actor,
      @RequestParam(defaultValue = "") String action,
      @RequestParam(defaultValue = "") String menu,
      @RequestParam(defaultValue = "") String entityId,
      @RequestParam(required = false) LocalDate from,
      @RequestParam(required = false) LocalDate to) {
    if (page < 1 || from != null && to != null && from.isAfter(to))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid audit query");
    var args = new HashMap<String, Object>();
    args.put("mode", mode.name());
    args.put("offset", (long) (page - 1) * 100);
    var query =
        new StringBuilder(
            """
SELECT id,actor,action,entity_id AS entityId,menu,feature,detail,created_at AS createdAt
FROM risk_audit WHERE data_mode=:mode
""");
    if (!actor.isBlank()) {
      query.append(" AND actor=:actor");
      args.put("actor", actor.strip());
    }
    if (!action.isBlank()) {
      query.append(
          " AND (LOCATE(:action,action)>0 OR LOCATE(:action,feature)>0 OR LOCATE(:action,detail)>0)");
      args.put("action", action.strip());
    }
    if (!menu.isBlank()) {
      query.append(" AND LOCATE(:menu,menu)>0");
      args.put("menu", menu.strip());
    }
    if (!entityId.isBlank()) {
      query.append(" AND entity_id=:entityId");
      args.put("entityId", entityId.strip());
    }
    if (from != null) {
      query.append(" AND created_at>=:start");
      args.put("start", from.atStartOfDay());
    }
    if (to != null) {
      query.append(" AND created_at<:end");
      args.put("end", to.plusDays(1).atStartOfDay());
    }
    var rows = jdbc.queryForList(query + " ORDER BY id DESC LIMIT 100 OFFSET :offset", args);
    for (var row : rows) {
      String act = String.valueOf(row.getOrDefault("action", ""));
      var fallback = AuditLog.describe(act);
      if (isBlank(row.get("menu"))) row.put("menu", fallback.menu());
      if (isBlank(row.get("feature"))) row.put("feature", fallback.feature());
      if (isBlank(row.get("detail"))) row.put("detail", fallbackDetail(act, row.get("entityId")));
    }
    return rows;
  }

  private static boolean isBlank(Object value) {
    return value == null || value.toString().isBlank();
  }

  private static String fallbackDetail(String action, Object entityId) {
    String id = entityId == null ? "" : entityId.toString();
    if (id.isBlank() || "0".equals(id)) return action;
    return "对象 ID=" + id + " (" + action + ")";
  }
}
