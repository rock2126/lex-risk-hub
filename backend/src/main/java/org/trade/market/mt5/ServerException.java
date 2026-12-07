package org.trade.market.mt5;

import org.trade.market.mt5.Msg;

/**
 Error reply from server on login and order opening/closing/modifying.
 */
public class ServerException extends RuntimeException
{
	/**
	 Error code.
	 */
	public Msg Code = Msg.values()[0];

	/**
	 Initialize ServerException.

	 @param code Exception code.
	 */
	public ServerException(Msg code)
	{
		super(code.toString());
		Code = code;
	}
}
