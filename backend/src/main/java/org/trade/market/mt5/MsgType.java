package org.trade.market.mt5;

/**
 Message type.
 */
public enum MsgType
{
    /**
     Trace.
     */
    Trace,
    /**
     Debug.
     */
    Debug,
    /**
     Information.
     */
    Info,
    /**
     Warning.
     */
    Warn,
    /**
     Error.
     */
    Error,
    /**
     Exception.
     */
    Exception;

    public static final int SIZE = Integer.SIZE;

    public int getValue()
    {
        return this.ordinal();
    }

    public static MsgType forValue(int value)
    {
        return values()[value];
    }
}
