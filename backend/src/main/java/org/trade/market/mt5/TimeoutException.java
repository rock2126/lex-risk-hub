package org.trade.market.mt5;

/**
 Trade timeout exception.
 */
public class TimeoutException extends Exception
{
    /**
     *
     */
    private static final long serialVersionUID = 1L;

    /**
     Initialize TimeoutException.

     @param message Exception message.
     */
    public TimeoutException(String message, Logger log)
    {
        super(message);
        log.warn(getMessage());
    }
}
