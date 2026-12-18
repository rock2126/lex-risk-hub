package com.mt5.lex.risk.source;

/** Native MT5 column mappings shared by the risk collector and read-through reports. */
final class Mt5Tables {
  private Mt5Tables() {}

  static final String USD_RATE = "CASE g.Currency WHEN 'USD' THEN 1 WHEN 'USC' THEN 0.01 END";
  static final String CLOSED_LOTS = "IF(t.Entry=2,t.VolumeClosedExt,t.VolumeExt)/100000000";
  static final String USD_PER_LOT = "CASE WHEN t.Price>0 AND t.ContractSize>0 AND t.RateProfit>0"
      + " THEN t.Price*t.ContractSize*t.RateProfit*(" + USD_RATE + ") END";

  /** SQL SUM skips nulls. For a monetary total that would turn incomplete pricing into a smaller total. */
  static String completeSum(String expression) {
    return "CASE WHEN COUNT(" + expression + ")=COUNT(*) THEN SUM(" + expression + ") END";
  }

  static final String GROUPS =
      """
        LEFT JOIN mt5_users u ON u.Login=t.Login
        LEFT JOIN mt5_groups g ON g.`Group`=u.`Group`
      """;
  static final String ACCOUNT =
      """
      SELECT CAST(t.Login AS CHAR) login, u.`Group` groupName, g.Currency currency,
             t.Balance balance, t.Equity equity, t.Margin margin, t.MarginFree marginFree,
             t.MarginLevel marginLevel, t.Credit credit, t.Profit profit, t.Floating floating
      FROM mt5_accounts t
      """
          + GROUPS;
  static final String POSITION =
      """
      SELECT CAST(t.Position AS CHAR) positionId, CAST(t.Login AS CHAR) login, t.Symbol symbol,
             u.`Group` groupName, g.Currency currency, IF(t.Action=0,'buy','sell') side,
             t.VolumeExt/100000000 lots, t.PriceOpen priceOpen, t.PriceCurrent priceCurrent,
             t.Profit profit, t.Storage swap, t.PriceSL priceSL, t.PriceTP priceTP,
             t.ContractSize unitsPerLot, t.TimeCreateMsc openTime, t.TimeUpdateMsc updatedAt,
             s.Point point, s.CurrencyBase baseCurrency, s.CurrencyProfit quoteCurrency,
             t.RateProfit profitRate
      FROM mt5_positions t
      """
          + GROUPS
          + " LEFT JOIN mt5_symbols s ON s.Symbol=t.Symbol";
  static final String ORDER =
      """
      SELECT CAST(t.`Order` AS CHAR) ticket, CAST(t.Login AS CHAR) login, t.Symbol symbol,
             t.Type orderType, t.PriceOrder priceOrder, t.VolumeCurrentExt/100000000 lots,
             t.TimeSetupMsc setupTime
      FROM mt5_orders t
      """;
  static final String DEAL_FIELDS =
      """
CAST(t.Deal AS CHAR) ticket, CAST(t.PositionID AS CHAR) positionId, CAST(t.Login AS CHAR) login,
t.Symbol symbol, t.Action action, t.Entry entryType, t.Reason reason, t.Price price,
t.VolumeExt/100000000 lots, t.VolumeClosedExt/100000000 closedLots,
t.Profit profit, t.Commission commission, t.Storage swap, t.Fee fee, t.TimeMsc dealTime
""";
}
