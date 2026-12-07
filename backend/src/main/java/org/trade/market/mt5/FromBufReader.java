package org.trade.market.mt5;

import org.trade.market.mt5.InBuf;
import org.trade.market.mt5.UDT;

public abstract class FromBufReader {
	public abstract Object ReadFromBuf(InBuf buf);
	public FromBufReader()
	{
	}
	public final String GetString(byte[] buf) {
		return UDT.readString(buf, 0, buf.length);
	}
}
