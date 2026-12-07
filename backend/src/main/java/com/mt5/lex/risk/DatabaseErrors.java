package com.mt5.lex.risk;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.TransientDataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice
public class DatabaseErrors {
  private static final Logger log = LoggerFactory.getLogger(DatabaseErrors.class);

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
