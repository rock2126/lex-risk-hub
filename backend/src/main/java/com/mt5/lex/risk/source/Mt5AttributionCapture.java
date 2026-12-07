package com.mt5.lex.risk.source;

import com.mt5.lex.risk.DataMode;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

/** Reads the account and its open positions in the same broker snapshot. */
@Service
public record Mt5AttributionCapture(
    Mt5SnapshotDatabase db, DataMode mode, LiveBalanceLedger ledger) {
  public Map<String, Object> capture(String login, String requestedServer) {
    mode.require("LIVE");
    String source = ledger.server();
    if (!requestedServer.isBlank() && !source.equals(requestedServer))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown MT5 server");
    return db.read(
        conn -> {
          var accounts =
              TradingDatabase.rows(
                  conn,
                  "SELECT a.*,u.Name name,u.EMail email FROM ("
                      + Mt5Tables.ACCOUNT
                      + ") a JOIN mt5_users u ON u.Login=a.login WHERE a.login=?",
                  login);
          if (accounts.isEmpty())
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown MT5 account");
          var account = accounts.get(0);
          account.put("server", source);
          account.put("groupAtCapture", account.remove("groupName"));
          account.put("floating", account.remove("profit"));
          var positions =
              TradingDatabase.rows(
                  conn,
                  "SELECT p.positionId ticket,p.symbol,p.side"
                      + " direction,p.lots,p.openTime,p.priceOpen,p.priceCurrent,p.priceSL"
                      + " sl,p.priceTP tp,p.swap,p.profit,p.currency,p.profit*(CASE p.currency WHEN"
                      + " 'USD' THEN 1 WHEN 'USC' THEN 0.01 END) profitUsd FROM ("
                      + Mt5Tables.POSITION
                      + ") p WHERE p.login=? ORDER BY p.positionId",
                  login);
          account.put("positions", positions);
          account.put("positionsCount", positions.size());
          return account;
        });
  }
}
