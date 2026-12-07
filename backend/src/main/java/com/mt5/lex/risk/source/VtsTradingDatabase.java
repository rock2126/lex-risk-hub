package com.mt5.lex.risk.source;

import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class VtsTradingDatabase extends TradingDatabase {
  public VtsTradingDatabase(Environment env) {
    super(env, "vts", "vts-db", "vts-trading-reader", "VTS 交易库", "UTC");
  }
}
