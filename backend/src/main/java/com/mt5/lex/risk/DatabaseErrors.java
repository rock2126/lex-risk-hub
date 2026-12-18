package com.mt5.lex.risk;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.TransientDataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.server.ResponseStatusException;

@RestControllerAdvice
public class DatabaseErrors {
  private static final Logger log = LoggerFactory.getLogger(DatabaseErrors.class);

  @ExceptionHandler(ResponseStatusException.class)
  public org.springframework.http.ResponseEntity<ProblemDetail> applicationError(ResponseStatusException failure) {
    // Only the application-supplied reason belongs in the response. Never expose a JDBC
    // exception, validation dump, secret value or nested stack trace through /error.
    var problem = failure.getBody();
    if (failure.getStatusCode().is5xxServerError() && problem.getProperties() == null)
      problem.setDetail("服务暂时不可用");
    return org.springframework.http.ResponseEntity.status(failure.getStatusCode())
        .headers(failure.getHeaders()).body(problem);
  }

  @ExceptionHandler(DataAccessException.class)
  public ProblemDetail unavailable(DataAccessException failure) {
    Throwable cause = failure.getMostSpecificCause();
    String sqlState = cause instanceof java.sql.SQLException sql ? sql.getSQLState() : null;
    log.error(
        "Database request failed: class={}, SQLState={}",
        cause.getClass().getSimpleName(),
        sqlState);
    HttpStatus status =
        failure instanceof TransientDataAccessException
            ? HttpStatus.SERVICE_UNAVAILABLE
            : HttpStatus.INTERNAL_SERVER_ERROR;
    return ProblemDetail.forStatusAndDetail(status, "数据库请求失败，请稍后重试");
  }
}
