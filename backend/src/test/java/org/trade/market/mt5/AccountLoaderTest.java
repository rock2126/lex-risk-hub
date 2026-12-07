package org.trade.market.mt5;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class AccountLoaderTest {
    private final MT5API client = new MT5API(0, "", "localhost", 0);

    private AccountLoader loader() {
        client.Connection.SymBuild = 4774;
        return new AccountLoader(client, new CmdHandler(client), client.Connection);
    }

    // Synthetic fixture for the existing layout, including one following account section.
    private static byte[] section(boolean fullCatalog, boolean changedSets) {
        ByteBuffer data = ByteBuffer.allocate(10000).order(ByteOrder.LITTLE_ENDIAN);
        data.position(2568 + 512);
        data.put("USD".getBytes(StandardCharsets.UTF_16LE));
        data.position(4228);
        data.putInt(0); // base groups
        data.putInt(0); // commissions
        data.put(new byte[656]).putInt(0); // leverage base and record count
        data.putInt(fullCatalog ? Msg.DONE.getValue() : Msg.OK.getValue());
        if (fullCatalog) {
            data.putInt(1);
            byte[] info = new byte[1952];
            byte[] name = "EURUSD".getBytes(StandardCharsets.UTF_16LE);
            System.arraycopy(name, 0, info, 8, name.length);
            data.put(info).put(new byte[1228]); // symbol and group
            data.put(new byte[7 * 2 * Integer.BYTES]); // quote and trade sessions
            data.put(new byte[80]).putInt(0); // tick settings and removal count
        }
        data.putInt(changedSets ? Msg.DONE.getValue() : Msg.OK.getValue());
        if (changedSets) {
            data.putInt(1).put(new byte[392]);
        }
        data.put((byte) 0x11).putInt(0); // empty tickers section
        return Arrays.copyOf(data.array(), data.position());
    }

    private void parse(boolean fullCatalog, boolean changedSets) throws Exception {
        InBuf input = new InBuf(section(fullCatalog, changedSets), 0);
        loader().LoadSymbols(input);
        assertEquals(0x11, input.Byte());
        assertEquals(0, input.Int());
        assertEquals(0, input.getLeft());
    }

    @Test
    void unchangedCatalogPreservesSessionsAndReadsUpdatedSets() throws Exception {
        parse(true, false);
        SymbolInfo info = client.Symbols.GetInfo("EURUSD");
        SymGroup group = client.Symbols.Groups.get("EURUSD");
        SymbolSessions sessions = client.Symbols.Sessions.get("EURUSD");
        assertNotNull(group);
        assertNotNull(sessions);
        parse(false, true);
        assertSame(info, client.Symbols.GetInfo("EURUSD"));
        assertSame(group, client.Symbols.Groups.get("EURUSD"));
        assertSame(sessions, client.Symbols.Sessions.get("EURUSD"));
    }

    @Test
    void fullCatalogReplacesObsoleteEntries() throws Exception {
        client.Symbols.Groups.put("OLD", new SymGroup());
        client.Symbols.Sessions.put("OLD", new SymbolSessions());
        parse(true, true);
        assertFalse(client.Symbols.Groups.containsKey("OLD"));
        assertFalse(client.Symbols.Sessions.containsKey("OLD"));
        assertEquals(1, client.Symbols.Infos.length);
        assertEquals("EURUSD", client.Symbols.Infos[0].Name);
    }

    @Test
    void truncatedSymbolSetLeavesPreviousCatalogIntact() throws Exception {
        parse(true, false);
        SymbolInfo[] previousInfos = client.Symbols.Infos;
        SymBaseInfo previousBase = client.Symbols.Base;
        SymbolSessions previousSessions = client.Symbols.Sessions.get("EURUSD");
        byte[] data = section(true, true);
        InBuf truncated = new InBuf(Arrays.copyOf(data, data.length - 6), 0);
        assertThrows(RuntimeException.class, () -> loader().LoadSymbols(truncated));
        assertSame(previousBase, client.Symbols.Base);
        assertSame(previousInfos, client.Symbols.Infos);
        assertSame(previousSessions, client.Symbols.Sessions.get("EURUSD"));
    }
}
