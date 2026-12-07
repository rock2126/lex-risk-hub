package org.trade.market.mt5;

/**
 Connect progress.

 @param sender Object that sent event
 @param args Event arguments
*/
@FunctionalInterface
public interface OnConnectProgress
{
	void invoke(MT5API sender, ConnectEventArgs args);
}
