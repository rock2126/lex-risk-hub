package com.mt5.lex.risk.source;

import com.mt5.lex.risk.engine.RiskEngine;
import com.mt5.lex.risk.rules.LiveRuleTemplates;
import org.springframework.context.annotation.*;
import org.springframework.jdbc.core.JdbcTemplate;

@Configuration
class NativeQuoteClients {
  @Bean
  NativeQuotes primaryQuotes(
      SnapshotSymbolCatalog symbolCatalog,
      JdbcTemplate jdbc,
      RiskEngine engine,
      LiveRuleTemplates rules,
      NativeQuoteConfiguration configurations) {
    return new NativeQuotes(false, symbolCatalog, jdbc, engine, rules, configurations);
  }

  @Bean
  NativeQuotes referenceQuotes(
      SnapshotSymbolCatalog symbolCatalog,
      JdbcTemplate jdbc,
      RiskEngine engine,
      LiveRuleTemplates rules,
      NativeQuoteConfiguration configurations) {
    if (configurations.find(2, NativeQuotes.REFERENCE).isPresent()
        && NativeQuotes.SOURCE == NativeQuotes.REFERENCE)
      throw new IllegalArgumentException("Reference and primary quote sources must be distinct");
    return new NativeQuotes(true, symbolCatalog, jdbc, engine, rules, configurations);
  }
}
