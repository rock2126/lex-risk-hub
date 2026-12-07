package org.trade.market.mt5.mt5;

import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class SubscriberTest {
    // Synthetic snapshots for id 1, timestamp 123 seconds, bid 100 and ask 101.
    private static final String BASIC = "65dede915d19";
    // Adds 456 milliseconds, fields 33 and 45, and a nested mask with fields 0 and 2.
    private static final String EXTENDED = "f5ffff2600001008800000dede915dd922774d87659dd08d01";
    private final MT5API client = new MT5API(0, "", "localhost", 0);

    @BeforeEach
    void subscribeOffline() throws IOException {
        SymbolInfo symbol = new SymbolInfo();
        symbol.Name = "TEST";
        symbol.Id = 1;
        symbol.Digits = 2;
        client.Symbols.Infos = new SymbolInfo[] {symbol};
        ServerRec server = new ServerRec();
        server.ServerName = "Test";
        client.ServerDetails = Map.entry(server, new java.util.ArrayList<>());
        client.Connection.Output = new DataOutputStream(OutputStream.nullOutputStream());
        client.Connection.Encryptor = new PackEncrypt(new byte[16]);
        client.Subscriber.Subscribe("TEST");
    }

    @Test
    void preservesMillisecondsAndAlignmentAcrossExtendedRecords() throws IOException {
        client.Subscriber.ParseSymbolData(new InBuf(HexFormat.of().parseHex(EXTENDED), 0));
        Quote quote = client.Subscriber.GetQuote("TEST");
        assertNotNull(quote);
        assertEquals(1.00, quote.Bid);
        assertEquals(1.01, quote.Ask);
        assertEquals(ConvertTo.DateTimeMs(123456), quote.Time);

        client.Subscriber.ParseSymbolData(new InBuf(HexFormat.of().parseHex(EXTENDED + BASIC), 0));
        assertEquals(ConvertTo.DateTimeMs(123000), client.Subscriber.GetQuote("TEST").Time);
    }

    @Test
    void truncatedExtensionDoesNotPublishPartialQuote() throws IOException {
        byte[] bytes = HexFormat.of().parseHex(EXTENDED);
        client.Subscriber.ParseSymbolData(new InBuf(Arrays.copyOf(bytes, bytes.length - 1), 0));
        assertNull(client.Subscriber.GetQuote("TEST"));
    }

    @Test
    void restoresExistingSubscriptionUsingNewSessionsSymbolIdAndFreshQuotes() throws IOException {
        client.Subscriber.ParseSymbolData(new InBuf(HexFormat.of().parseHex(BASIC), 0));
        assertNotNull(client.Subscriber.GetQuote("TEST"));

        ByteArrayOutputStream sent = new ByteArrayOutputStream();
        client.Connection = new Connection(client);
        client.Connection.Output = new DataOutputStream(sent);
        client.Connection.Encryptor = new PackEncrypt(new byte[16]);
        client.Symbols.Infos[0].Id = 42;

        client.Subscriber.Restore(new String[] {"TEST"});

        byte[] frame = sent.toByteArray();
        assertEquals(18, frame.length);
        assertEquals(0x69, frame[0]);
        byte[] request = new PackDecrypt(new byte[16]).Decrypt(Arrays.copyOfRange(frame, 9, frame.length));
        assertEquals(9, request[0]);
        assertEquals(1, NativeAuth.le(request).getInt(1));
        assertEquals(42, NativeAuth.le(request).getInt(5));
        assertArrayEquals(new String[] {"TEST"}, client.Subscriber.Subscriptions());
        assertNull(client.Subscriber.GetQuote("TEST"), "A new session must not return the old quote");
        assertEquals(frame.length, sent.size(), "Reading a pending quote must not repeat the subscription");
    }

    @Test
    void restoreDropsSymbolsRemovedFromNewSession() throws IOException {
        ByteArrayOutputStream sent = new ByteArrayOutputStream();
        client.Connection.Output = new DataOutputStream(sent);
        client.Connection.Encryptor = new PackEncrypt(new byte[16]);
        client.Symbols.Infos = new SymbolInfo[0];

        client.Subscriber.Restore(new String[] {"TEST"});

        assertArrayEquals(new String[0], client.Subscriber.Subscriptions());
        byte[] frame = sent.toByteArray();
        assertEquals(14, frame.length);
        byte[] request = new PackDecrypt(new byte[16]).Decrypt(Arrays.copyOfRange(frame, 9, frame.length));
        assertEquals(9, request[0]);
        assertEquals(0, NativeAuth.le(request).getInt(1));
    }
}
