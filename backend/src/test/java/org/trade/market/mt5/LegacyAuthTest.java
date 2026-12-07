package org.trade.market.mt5;

import java.io.*;
import java.net.*;
import java.util.Arrays;
import java.util.concurrent.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

class LegacyAuthTest {
    @ParameterizedTest @ValueSource(strings={"peer-closed", "build-5830", "upgrade"})
    void negotiatesOnFreshSocketAndPreservesSessionSequence(String mode) throws Exception { runPeer(mode); }

    @ParameterizedTest @ValueSource(strings={"bad-proof", "rejected", "bad-extension", "missing-seed", "modern-without-upgrade"})
    void rejectsUnverifiedLegacySessionWithoutSendingSync(String mode) throws Exception { runPeer(mode); }

    private void runPeer(String mode) throws Exception {
        try (ServerSocket server = new ServerSocket(0, 2, InetAddress.getLoopbackAddress())) {
            server.setSoTimeout(4000);
            FutureTask<Void> task = new FutureTask<>(() -> {
                try (Socket first = server.accept()) {
                    first.setSoTimeout(4000);
                    NativeAuth.readReply(first.getInputStream(), 251, 1);
                    if (mode.equals("build-5830")) {
                        byte[] challenge = new byte[102];
                        NativeAuth.le(challenge).putShort(12, (short)5830);
                        reply(first, 251, 1, challenge);
                        assertEquals(-1, first.getInputStream().read());
                    }
                }
                try (Socket peer = server.accept()) {
                    peer.setSoTimeout(4000);
                    InputStream input = peer.getInputStream();
                    byte[] hello = NativeAuth.readReply(input, 0, 0);
                    assertEquals(34, hello.length);
                    assertEquals(4, hello[1]);
                    assertEquals(123, NativeAuth.le(hello).getLong(6));
                    boolean upgrade = mode.equals("upgrade");
                    byte[] challenge = new byte[32];
                    NativeAuth.le(challenge).putInt(2, upgrade ? 1035 : 0)
                        .putShort(6, (short)(upgrade || mode.equals("modern-without-upgrade") ? 6230 : 5660));
                    Arrays.fill(challenge, 8, 24, (byte)0x77);
                    reply(peer, 0, 0, challenge);
                    if (mode.equals("modern-without-upgrade")) {
                        assertEquals(-1, input.read());
                        return null;
                    }
                    if (upgrade) {
                        byte[] extended = NativeAuth.readReply(input, 251, 1);
                        assertArrayEquals(Arrays.copyOfRange(hello, 14, 30), Arrays.copyOfRange(extended, 32, 48));
                        byte[] extendedChallenge = new byte[102];
                        NativeAuth.le(extendedChallenge).putShort(12, (short)6230);
                        Arrays.fill(extendedChallenge, 14, 30, (byte)0x77);
                        reply(peer, 251, 1, extendedChallenge);
                        byte[] proof = NativeAuth.readReply(input, 252, 2);
                        byte[] auth = new byte[1009];
                        byte[] digest = NativeAuth.passwordDigest(123, "testPassword");
                        System.arraycopy(NativeAuth.hash("SHA-256", digest, Arrays.copyOfRange(proof, 56, 72)), 0, auth, 64, 32);
                        auth[980] = 28; NativeAuth.le(auth).putInt(981, 24);
                        reply(peer, 252, 2, auth);
                        readSync(input, 3, NativeAuth.buildTable(digest, new byte[256]));
                        return null;
                    }
                    byte[] digest = NativeAuth.legacyDigest(123, "testPassword");
                    byte[] proof = NativeAuth.readReply(input, 1, 1);
                    assertEquals(34, proof.length);
                    assertArrayEquals(NativeAuth.legacyProof(digest, Arrays.copyOfRange(challenge, 8, 24)), Arrays.copyOfRange(proof, 2, 18));
                    byte[] auth = new byte[334];
                    NativeAuth.le(auth).putShort(24, (short)5660).putShort(26, (short)5660);
                    System.arraycopy(NativeAuth.legacyProof(digest, Arrays.copyOfRange(proof, 18, 34)), 0, auth, 28, 16);
                    auth[44] = (byte)(mode.equals("missing-seed") ? 8 : 7);
                    NativeAuth.le(auth).putInt(45, mode.equals("bad-extension") ? Integer.MAX_VALUE : 256);
                    auth[305] = 28; NativeAuth.le(auth).putInt(306, 24);
                    if (mode.equals("bad-proof")) auth[28] ^= 1;
                    if (mode.equals("rejected")) NativeAuth.le(auth).putInt(4, 1001);
                    reply(peer, 1, 1, auth);
                    if (Arrays.asList("bad-proof", "rejected", "bad-extension", "missing-seed").contains(mode))
                        assertEquals(-1, input.read());
                    else readSync(input, 2, NativeAuth.buildTable(digest, new byte[256]));
                }
                return null;
            });
            Thread thread = new Thread(task); thread.setDaemon(true); thread.start();
            MT5API client = new MT5API(123, "testPassword", server.getInetAddress().getHostAddress(), server.getLocalPort());
            client.ChallengeSolver = challenge -> 42;
            try {
                if (Arrays.asList("peer-closed", "build-5830", "upgrade").contains(mode))
                    client.Connection.Login(false, client.Log);
                else assertThrows(IOException.class, () -> client.Connection.Login(false, client.Log));
                task.get(6, TimeUnit.SECONDS);
            } finally { client.Connection.Close(); }
        }
    }
    private static void reply(Socket peer, int type, int sequence, byte[] body) throws IOException {
        NativeAuth.writeFrame(peer.getOutputStream(), type, sequence, NativeAuth.bootstrap(body, true));
    }
    private static void readSync(InputStream input, int sequence, byte[] table) throws IOException {
        byte[] header = NativeAuth.readFully(input, 9);
        assertEquals(12, header[0]); assertEquals(sequence, NativeAuth.le(header).getShort(5));
        byte[] data = NativeAuth.readFully(input, NativeAuth.le(header).getInt(1));
        byte[] plain = new PackDecrypt(table).Decrypt(data);
        assertEquals(0x22, plain[0]); assertEquals(sequence == 2 ? -1L : 0x3fc, NativeAuth.le(plain).getLong(5));
        if (sequence == 2) {
            assertEquals(0x27, plain[13]); assertEquals(4, NativeAuth.le(plain).getInt(14));
            assertEquals(0, NativeAuth.le(plain).getInt(18));
        }
        boolean declarationSeen = false;
        for (int offset = 0; offset < plain.length;) {
            int tag = plain[offset] & 255, size = NativeAuth.le(plain).getInt(offset + 1);
            offset += 5;
            if (tag == 0x7f) {
                String declaration = new String(plain, offset, size, java.nio.charset.StandardCharsets.UTF_16LE);
                assertTrue(declaration.contains("\tdevid=4LK8F7J843\t"));
                declarationSeen = true;
            }
            offset += size;
        }
        assertTrue(declarationSeen);
    }
}
