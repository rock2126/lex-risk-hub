package com.mt5.lex.risk.rules;

import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;
import com.mt5.lex.risk.DataMode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.Principal;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/rules/clones")
public class RuleCloning {
  public record Request(
      UUID requestId, long source, long target, Map<Long, Long> revisions, String name) {}

  private final JdbcTemplate jdbc;
  private final DataMode mode;
  private final RuleController rules;
  private final ObjectMapper json;

  public RuleCloning(JdbcTemplate jdbc, DataMode mode, RuleController rules, ObjectMapper json) {
    this.jdbc = jdbc;
    this.mode = mode;
    this.rules = rules;
    this.json = json;
  }

  @PostMapping
  @Transactional
  public List<Long> clone(@RequestBody Request request, Principal actor) {
    if (request.requestId == null
        || request.revisions == null
        || request.revisions.isEmpty()
        || request.revisions.size() > 1000
        || (request.name != null
            && (request.revisions.size() != 1
                || request.name.isBlank()
                || request.name.length() > 200)))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid rule selection");
    mode.requireSource(request.source);
    mode.requireSource(request.target);
    var ids = new TreeMap<>(request.revisions);
    String signature =
        request.source
            + "/"
            + request.target
            + "/"
            + ids
            + "/"
            + Objects.toString(request.name, "");
    byte[] hash = digest(signature);
    String requestId = request.requestId.toString();
    jdbc.update(
        "INSERT INTO rule_clone_request(request_id,actor,data_mode,signature) VALUES(?,?,?,?) ON"
            + " DUPLICATE KEY UPDATE request_id=request_id",
        requestId,
        actor.getName(),
        mode.name(),
        hash);
    var previous =
        jdbc.queryForMap(
            "SELECT actor,data_mode,signature,result FROM rule_clone_request WHERE request_id=? FOR"
                + " UPDATE",
            requestId);
    if (!actor.getName().equals(previous.get("actor"))
        || !mode.name().equals(previous.get("data_mode"))
        || !Arrays.equals(hash, (byte[]) previous.get("signature")))
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Clone request already used");
    if (previous.get("result") != null) {
      try {
        return json.readerForListOf(Long.class).readValue(previous.get("result").toString());
      } catch (tools.jackson.core.JacksonException e) {
        throw new IllegalStateException("Invalid clone receipt", e);
      }
    }
    var platforms =
        jdbc.queryForList(
            "SELECT platform FROM risk_source WHERE id IN (?,?) AND active=TRUE ORDER BY id FOR"
                + " SHARE",
            String.class,
            request.source,
            request.target);
    if (platforms.size() != (request.source == request.target ? 1 : 2)
        || new HashSet<>(platforms).size() != 1)
      throw new ResponseStatusException(
          HttpStatus.BAD_REQUEST, "Choose active sources on the same platform");
    List<Long> result = new ArrayList<>();
    for (var entry : ids.entrySet()) {
      var original =
          jdbc
              .query(
                  "SELECT config FROM risk_rule WHERE id=? AND source_id=? AND revision=? FOR"
                      + " SHARE",
                  (rs, i) -> {
                    try {
                      return (ObjectNode) json.readTree(rs.getString(1));
                    } catch (tools.jackson.core.JacksonException e) {
                      throw new IllegalStateException("Invalid stored rule", e);
                    }
                  },
                  entry.getKey(),
                  request.source,
                  entry.getValue())
              .stream()
              .findFirst()
              .orElseThrow(
                  () -> new ResponseStatusException(HttpStatus.CONFLICT, "Source rules changed"));
      original.put("dataSourceId", request.target);
      original.put("enabled", false);
      if (request.name != null) original.put("name", request.name.strip());
      result.add(rules.create(original, actor).get("id"));
    }
    jdbc.update(
        "UPDATE rule_clone_request SET result=? WHERE request_id=?",
        json.valueToTree(result).toString(),
        requestId);
    return result;
  }

  private byte[] digest(String text) {
    try {
      return MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8));
    } catch (NoSuchAlgorithmException e) {
      throw new IllegalStateException(e);
    }
  }
}
