package org.trade.market.mt5;

import java.io.EOFException;
import java.time.LocalDate;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

/** 券商 M1 按日读取。每个独立历史连接最多有一个在途请求，失败后销毁该连接。 */
public final class HistoryDayReader implements AutoCloseable {
    private MT5API api;
    private static final class Request {
        final String symbol;
        final CompletableFuture<List<Bar>> response = new CompletableFuture<>();
        Request(String symbol) { this.symbol = symbol; }
    }

    public static List<Bar> read(long login, String password, String host, int port,
                                 String symbol, LocalDate date, int timeoutMillis) throws Exception {
        try (var reader = new HistoryDayReader()) {
            return reader.readDay(login, password, host, port, symbol, date, timeoutMillis);
        }
    }

    public synchronized List<Bar> readDay(long login, String password, String host, int port,
                                          String symbol, LocalDate date, int timeoutMillis) throws Exception {
        if (timeoutMillis < 1000 || timeoutMillis > 30_000 || date == null || date.getYear() < 1970
                || date.getYear() > 2097 || symbol == null || symbol.isBlank() || symbol.length() > 31
                || symbol.indexOf('\0') >= 0) throw new IllegalArgumentException("INVALID_HISTORY_REQUEST");
        try {
            if (api == null || !api.Connected() || api.User != login || api.Port != port
                    || !Objects.equals(api.Password, password) || !Objects.equals(api.Host, host)) {
                close();
                api = new MT5API(login, password, host, port);
                api.ConnectTimeout = timeoutMillis;
                api.ProcessEventsIn = ProcessEvents.SingleThread;
                // 捕获本连接自己的请求槽，旧连接的回调不能完成新连接的请求。
                var slot = new java.util.concurrent.atomic.AtomicReference<Request>();
                current = slot;
                api.OnConnectProgress.addListener((sender, event) -> {
                    var request = slot.get();
                    if (event.Progress == ConnectProgress.Disconnect && request != null)
                        request.response.completeExceptionally(event.Exception == null
                            ? new EOFException("HISTORY_DISCONNECTED") : event.Exception);
                });
                api.OnQuoteHistory.addListener((sender, event) -> {
                    var request = slot.get();
                    if (request == null) return;
                    if (!request.symbol.equals(event.Symbol))
                        request.response.completeExceptionally(new IllegalStateException("HISTORY_SYMBOL_MISMATCH"));
                    else request.response.complete(event.Bars.stream().map(Bar::clone).toList());
                });
                api.Connector.go(timeoutMillis, host, port);
            }
            var request = new Request(symbol);
            current.set(request);
            api.RequestQuoteHistoryDay(symbol, date.getYear(), date.getMonthValue(), date.getDayOfMonth());
            return request.response.get(timeoutMillis, TimeUnit.MILLISECONDS);
        } catch (Exception failure) {
            close();
            throw failure;
        } finally {
            if (current != null) current.set(null);
        }
    }

    private java.util.concurrent.atomic.AtomicReference<Request> current;

    @Override public synchronized void close() {
        if (api == null) return;
        api.Connector.stop();
        if (api.Connection != null) api.Connection.Close();
        api.Disconnect();
        api = null;
        current = null;
    }
}
