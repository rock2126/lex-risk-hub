package com.mt5.lex.risk.reports;

import com.fasterxml.jackson.databind.JsonNode;
import com.mt5.lex.risk.DataMode;
import com.mt5.lex.risk.JsonValues;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/reports/{dataset}/details")
public record ReportDetails(DataMode mode, JdbcTemplate jdbc, JsonValues json) {
  public record Selection(long id, String section, String subject, JsonNode query) {}

  @GetMapping("/sections")
  public List<String> sections(@PathVariable String dataset) {
    mode.require("DEMO");
    return jdbc.queryForList(
        "SELECT DISTINCT section_name FROM demo_report_detail WHERE dataset=? AND"
            + " section_name<>'client-profile' ORDER BY section_name",
        String.class,
        dataset);
  }

  @GetMapping
  public List<Selection> choices(
      @PathVariable String dataset,
      @RequestParam String section,
      @RequestParam(defaultValue = "") String subject,
      @RequestParam(defaultValue = "1") int page) {
    mode.require("DEMO");
    if (page < 1) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid page");
    return jdbc.query(
        """
        SELECT id,section_name,subject,query_params FROM demo_report_detail
        WHERE dataset=? AND section_name=? AND (?='' OR LOCATE(?,subject)>0)
        ORDER BY subject,id LIMIT 51 OFFSET ?
        """,
        (rs, i) ->
            new Selection(
                rs.getLong(1), rs.getString(2), rs.getString(3), json.parse(rs.getString(4))),
        dataset,
        section,
        subject,
        subject,
        (long) (page - 1) * 50);
  }

  @GetMapping("/{id}")
  public JsonNode payload(@PathVariable String dataset, @PathVariable long id) {
    mode.require("DEMO");
    return jdbc
        .query(
            "SELECT payload FROM demo_report_detail WHERE dataset=? AND id=?",
            (rs, i) -> json.parse(rs.getString(1)),
            dataset,
            id)
        .stream()
        .findFirst()
        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
  }
}
