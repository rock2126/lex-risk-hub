package org.trade.market.mt5;

import org.trade.market.mt5.ConnectProgress;

/**
 Connect event argumnets.
*/
public class ConnectEventArgs
{
	/**
	 Connect exception. Can be null.
	*/
	public Exception Exception;
	/**
	 Connect exception. Can be null.
	*/
	public ConnectProgress Progress = ConnectProgress.values()[0];
}
