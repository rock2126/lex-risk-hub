package org.trade.market.mt5.mt5;

import org.trade.market.mt5.mt5.Quote;

/**
 New quote

 @param api Sender</paerram>
 @param quote Quote
*/
@FunctionalInterface
public interface OnQuote
{
	void invoke(MT5API sender, Quote quote);
}
