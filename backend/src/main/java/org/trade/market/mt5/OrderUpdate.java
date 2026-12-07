package org.trade.market.mt5;

import org.trade.market.mt5.DealInternal;
import org.trade.market.mt5.TransactionInfo;
import org.trade.market.mt5.UpdateType;

public class OrderUpdate
{
	public TransactionInfo Trans;
	public OrderInternal OrderInternal;
	public DealInternal Deal;
	public DealInternal OppositeDeal;
	public UpdateType Type;
	public Order Order;
}
