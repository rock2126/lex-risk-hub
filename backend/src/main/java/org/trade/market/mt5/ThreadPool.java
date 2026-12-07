package org.trade.market.mt5;

import org.trade.market.mt5.Logger;

import java.util.concurrent.CompletableFuture;

public class ThreadPool
{
    static Logger Log = new Logger("ThreadPool");
    //public static ExecutorService Executor = Executors.newFixedThreadPool(10);

    public static void QueueUserWorkItem(Runnable worker)
    {
        //Executor.execute(worker);
        CompletableFuture.runAsync(worker);
//        CompletableFuture.runAsync(worker)
//                .orTimeout(300, TimeUnit.SECONDS)
//                .exceptionally(throwable -> {
//                    Log.error(throwable.getMessage());
//                    return null;
//                });
    }

}
