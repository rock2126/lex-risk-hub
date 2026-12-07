package org.trade.market.mt5;

/**
 Order update notification from server

 @param sender Sender
 @param update Update details
 @param order Order
 */
@FunctionalInterface
public interface OnQuoteHistory
{
    void invoke(MT5API sender, QuoteHistoryEventArgs args);
}
