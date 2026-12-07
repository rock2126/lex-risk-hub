package org.trade.market.mt5;

import org.trade.market.mt5.DealInternal;

import java.util.List;

public class OrderHistoryEventArgs
{
    public List<Order> Orders;
    public List<DealInternal> InternalDeals;
    public List<OrderInternal> InternalOrders;
    public int Action;
}
