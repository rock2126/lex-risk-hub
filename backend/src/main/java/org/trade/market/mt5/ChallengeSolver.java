package org.trade.market.mt5;

import java.io.IOException;

/** Computes the raw extension 28 result before login/build/challenge XOR. */
@FunctionalInterface
public interface ChallengeSolver {
    long compute(byte[] challenge) throws IOException;
}
