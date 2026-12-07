package org.trade.market.mt5;

import org.trade.market.mt5.OrderHistoryEventArgs;
import org.trade.market.mt5.TimeoutException;

import java.io.IOException;

/**
 Order history

 @param api Sender</paerram>
 @param orders Orders
*/
@FunctionalInterface
public interface OnTradeHistory
{
	void invoke(MT5API sender, OrderHistoryEventArgs args) throws IOException, TimeoutException, ConnectException;
}
