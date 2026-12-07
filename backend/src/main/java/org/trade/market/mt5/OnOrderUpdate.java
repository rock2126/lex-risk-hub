package org.trade.market.mt5;

import org.trade.market.mt5.MT5API;
import org.trade.market.mt5.OrderUpdate;

/**
 Order update notification from server

 @param sender Sender
 @param update Update details
 @param order Order
*/
@FunctionalInterface
public interface OnOrderUpdate
{
	void invoke(MT5API sender, OrderUpdate update);
}
