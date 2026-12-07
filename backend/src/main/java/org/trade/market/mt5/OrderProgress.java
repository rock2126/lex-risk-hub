package org.trade.market.mt5;

import org.trade.market.mt5.InBuf;
import org.trade.market.mt5.TransactionInfo;

public class OrderProgress extends FromBufReader
{
	public TransactionInfo OrderUpdate;
	public TradeRequest TradeRequest;
	public TradeResult TradeResult;
	public org.trade.market.mt5.DealsResult DealsResult;
	@Override
	public Object ReadFromBuf(InBuf buf)
	{
		int endInd = buf.Ind + 0;
		OrderProgress st = new OrderProgress();
		if (buf.Ind != endInd)
		{
			throw new RuntimeException("Wrong reading from buffer(buf.Ind != endInd): " + buf.Ind + " != " + endInd);
		}
		return st;
	}
}
