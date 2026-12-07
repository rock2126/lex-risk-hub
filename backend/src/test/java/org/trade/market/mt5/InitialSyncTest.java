package org.trade.market.mt5;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class InitialSyncTest {
    private final MT5API client = new MT5API(0, "", "localhost", 0);
    private final CmdHandler handler = new CmdHandler(client);

    private void processEmptyUpdate(OutputStream output) {
        client.Connection.Output = new DataOutputStream(output);
        client.Connection.Encryptor = new PackEncrypt(new byte[16]);
        new AccountLoader(client, handler, client.Connection).Parse(new InBuf(new byte[4], 0));
    }

    @Test
    void completesAfterAcknowledgement() throws Exception {
        processEmptyUpdate(OutputStream.nullOutputStream());
        handler.initialSync.get(1, TimeUnit.SECONDS);
        assertTrue(client.GotAccountInfo);
    }

    @Test
    void failedAcknowledgementLeavesSyncIncomplete() {
        IOException failure = new IOException("Connection closed during acknowledgement");
        processEmptyUpdate(new OutputStream() {
            @Override public void write(int value) throws IOException { throw failure; }
        });
        ExecutionException error = assertThrows(ExecutionException.class,
                () -> handler.initialSync.get(1, TimeUnit.SECONDS));
        assertSame(failure, error.getCause());
        assertFalse(client.GotAccountInfo);
    }

    @Test
    void disconnectBeforeFirstUpdateWakesWaitingConnector() throws InterruptedException {
        client.Connection.Input = new DataInputStream(InputStream.nullInputStream());
        handler.StartCmdHandler(client.Connection);
        ExecutionException error = assertThrows(ExecutionException.class,
                () -> handler.initialSync.get(2, TimeUnit.SECONDS));
        assertEquals("Server closed the stream", error.getCause().getMessage());
        handler.Thread.join(2000);
        assertFalse(handler.getRunning());
        assertFalse(client.GotAccountInfo);
    }

    @Test
    void cancellationEndsPendingSync() {
        handler.StopCmdHandler();
        ExecutionException error = assertThrows(ExecutionException.class,
                () -> handler.initialSync.get(1, TimeUnit.SECONDS));
        assertInstanceOf(ConnectException.class, error.getCause());
        assertFalse(client.GotAccountInfo);
    }
}
