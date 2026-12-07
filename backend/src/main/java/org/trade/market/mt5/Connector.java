package org.trade.market.mt5;

import org.trade.market.mt5.CmdHandler;
import org.trade.market.mt5.OrderType;
import org.trade.market.mt5.TimeoutException;

import java.util.Arrays;
import java.util.LinkedList;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.atomic.AtomicBoolean;

class Connector
{
	private MT5API QC;
	private MyThread ConnectThread;
	private Logger Log;
	private AtomicBoolean stop = new AtomicBoolean(false);

	public Connector(MT5API qc)
	{
		QC = qc;
		Log = qc.Log;

	}

	Object ConnectLock = new Object();
	public final void go(int msTimeout, String host, int port) throws Exception {
		stop.set(false);
		while(true) {
			if (QC.Connected())
				return;
			if (ConnectThread != null) {
				if (ConnectThread.IsAlive())
					if (ConnectThread.Timeout == false)
						if (ConnectThread.Join(msTimeout))
							if (ConnectThread.Exception != null)
								throw ConnectThread.Exception;
							else
								return;
			}
			synchronized (ConnectLock) {
				if (QC.Connected())
					return;
				if (ConnectThread != null)
					if (ConnectThread.IsAlive())
						if (ConnectThread.Timeout == false)
							continue;
				QC.Host = host;
				QC.Port = port;
				MyThread.ThrowableRunnable runnable = () -> {
					ConnectToAccount();
				};
				ConnectThread = new MyThread(runnable);
				if (QC.CmdHandler != null)
					QC.CmdHandler.stop();
				if (QC.Connection != null)
					QC.Connection.Close();
				QC.GotAccountInfo = false;
				QC.TimeoutDuringConnect = false;
				ConnectThread.Start();
				break;
			}
		}
		if (ConnectThread.Join(msTimeout)) {
			if (ConnectThread.Exception == null) {
				LinkedList<String> subscriptions = new LinkedList<String>(Arrays.asList(QC.Subscriptions()));
				for (Order order : QC.GetOpenedOrders())
					if (order.OrderType == OrderType.Buy || order.OrderType == OrderType.Sell)
						if (!subscriptions.contains(order.Symbol))
							subscriptions.add(order.Symbol);
				if (subscriptions.size() > 0)
					QC.Subscriber.Restore(subscriptions.toArray(new String[0]));
				QC.OnConnectCall(null, ConnectProgress.Connected);
			} else {
				QC.OnConnectCall(ConnectThread.Exception, ConnectProgress.Exception);
				throw ConnectThread.Exception;
			}
		} else {
			QC.TimeoutDuringConnect = true;
			TimeoutException ex = new TimeoutException("Not connected in " + msTimeout + " ms", QC.Log);
			QC.OnConnectCall(ex, ConnectProgress.Exception);
			throw ex;
		}
	}

	public final void runAsync(int msTimeout)
	{
		new Thread(() -> {
			try
			{
				go(msTimeout, QC.Host, QC.Port);
			} catch (Exception e) {

			}
		}).start();
	}

	public final void stop() {
		stop.set(true);
		CmdHandler cmd = QC.CmdHandler;
		if (cmd != null && !cmd.initialSync.isDone())
			cmd.stop();
	}

	private void ConnectToAccount() throws Exception {
		Connection con = new Connection(QC);
		con.Login(false, QC.Log); // login
		CmdHandler cmd = new CmdHandler(QC);
		QC.Connection = con;
		QC.CmdHandler = cmd;
		cmd.StartCmdHandler(con);
		if (stop.get())
			cmd.stop();
		try {
			cmd.initialSync.get();
		} catch (ExecutionException ex) {
			cmd.stop();
			con.Close();
			throw new ConnectException("MT5 initial synchronization failed", ex.getCause());
		} catch (InterruptedException ex) {
			cmd.stop();
			con.Close();
			Thread.currentThread().interrupt();
			throw ex;
		}
	}
}
