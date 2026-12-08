package com.mt5.lex.risk.source;

import com.mt5.lex.risk.engine.RiskEngine;
import com.mt5.lex.risk.rules.LiveRuleTemplates;
import org.springframework.context.annotation.*;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;

@Configuration
class NativeQuoteClients {
  @Bean
  NativeQuotes primaryQuotes(
      Environment env,
      Mt5SnapshotDatabase db,
      JdbcTemplate jdbc,
      RiskEngine engine,
      LiveRuleTemplates rules) {
    return new NativeQuotes(false, env, db, jdbc, engine, rules);
  }

  @Bean
  NativeQuotes referenceQuotes(
      Environment env,
      Mt5SnapshotDatabase db,
      JdbcTemplate jdbc,
      RiskEngine engine,
      LiveRuleTemplates rules) {
    if (!env.getProperty("LEX_MT5_REFERENCE_HOST", "").isBlank()
        && NativeQuotes.SOURCE == NativeQuotes.REFERENCE)
      throw new IllegalArgumentException("Reference and primary quote sources must be distinct");
    return new NativeQuotes(true, env, db, jdbc, engine, rules);
  }
}
