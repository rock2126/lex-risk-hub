package org.trade.market.mt5;

import org.trade.market.mt5.OrderProgress;

/**
 Order update notification from server

 @param sender Sender</paerram>
 /// @param update Progress details
 @param order Order
*/
@FunctionalInterface
public interface OnOrderProgress
{
	void invoke(MT5API sender, OrderProgress progress);
}
