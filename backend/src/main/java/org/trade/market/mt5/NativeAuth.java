package org.trade.market.mt5;

import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.spec.*;

/** Port of Portexa packages/mt5/internal/protocol/{handshake,crypto,wire}.go.
 * Copyright (c) 2026 Portexa contributors. See META-INF/LICENSE-Portexa. */
final class NativeAuth {
    static final int CLIENT_BUILD = 6300, MINIMUM_BUILD = 5916, MAX_FRAME = 16 * 1024 * 1024;
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final byte[] MASK = hex("41b67f58380cf02d7b3908fe21bb4158");
    private static final byte[] TAIL = hex(
        "0000400000000000018800000100000000000000000000000888c40401000000" +
        "000080000000000001a80000010000000000000000000000f4002fc13c461217" +
        "b01f5a967b0000003401000000000000");

    static final class Session {
        final int serverBuild, tradeBuild, symbolBuild, nextSequence;
        final byte[] challenge, table, extension28;
        Session(int build, byte[] challenge, byte[] table, byte[] extension) {
            this(build, build, build, 3, challenge, table, extension);
        }
        Session(int build, int tradeBuild, int symbolBuild, int nextSequence,
                byte[] challenge, byte[] table, byte[] extension) {
            this.serverBuild = build; this.challenge = challenge; this.table = table; this.extension28 = extension;
            this.tradeBuild = tradeBuild; this.symbolBuild = symbolBuild; this.nextSequence = nextSequence;
        }
    }

    /** Raised only before submitting account proof, allowing fresh-connection negotiation. */
    static final class NegotiationRequired extends IOException {
        NegotiationRequired(String message) { super(message); }
        NegotiationRequired(String message, Throwable cause) { super(message, cause); }
    }

    static Session authenticate(InputStream input, OutputStream output, long login, String password) throws IOException {
        return authenticateExtended(input, output, login, password, null);
    }

    static Session authenticateExtended(InputStream input, OutputStream output, long login, String password,
                                        byte[] instance) throws IOException {
        validate(login, password);
        byte[] hello = new byte[128], random = random(16);
        ByteBuffer h = le(hello);
        h.putLong(0, random[0]); // Signed byte extended to 64 bits, as in Go.
        hello[8] = 4;
        h.putShort(10, (short) CLIENT_BUILD).putShort(12, (short)20813).putLong(16, login);
        for (int i=1; i<16; i++) hello[32] += random[i];
        System.arraycopy(random, 1, hello, 33, 15);
        if (instance != null) System.arraycopy(instance, 0, hello, 32, 16);
        System.arraycopy(TAIL, 0, hello, 48, TAIL.length);
        writeFrame(output, 251, 1, bootstrap(hello, true));
        byte[] challengeReply;
        try {
            challengeReply = readReply(input, 251, 1);
        } catch (EOFException closedBeforeChallenge) {
            throw new NegotiationRequired("MT5 endpoint closed before extended challenge", closedBeforeChallenge);
        }
        checkStatus(challengeReply, "extended hello");
        if (challengeReply.length < 30) throw new IOException("Truncated MT5 server challenge");
        int build = Short.toUnsignedInt(le(challengeReply).getShort(12));
        if (build < MINIMUM_BUILD) {
            if (build >= LegacyAuth.MINIMUM_BUILD)
                throw new NegotiationRequired("MT5 server build=" + build + " requires initial negotiation");
            throw new IOException("Unsupported MT5 server build=" + build + ", clientBuild=" + CLIENT_BUILD);
        }
        byte[] challenge = Arrays.copyOfRange(challengeReply, 14, 30);
        byte[] digest = passwordDigest(login, password);
        byte[] clientChallenge = random(16), proof = random(268);
        System.arraycopy(legacyProof(legacyDigest(login, password), challenge), 0, proof, 8, 16);
        System.arraycopy(hash("SHA-256", digest, challenge), 0, proof, 24, 32);
        System.arraycopy(clientChallenge, 0, proof, 56, 16);
        Arrays.fill(proof, 0x50, 0x60, (byte)0);
        Arrays.fill(proof, 0x68, 0x70, (byte)0);
        Arrays.fill(proof, 0x80, 0x84, (byte)0);
        writeFrame(output, 252, 2, bootstrap(proof, true));
        byte[] reply = readReply(input, 252, 2);
        checkStatus(reply, "account authentication");
        if (reply.length < 980) throw new IOException("Truncated MT5 authentication reply");
        if (!MessageDigest.isEqual(hash("SHA-256", digest, clientChallenge), Arrays.copyOfRange(reply, 64, 96)))
            throw new IOException("MT5 server proof authentication failed");
        byte[] extension = new byte[0];
        for (int offset=980; offset<reply.length;) {
            if (reply.length-offset < 5) throw new IOException("Truncated MT5 auth extension header");
            int tag = reply[offset] & 255, length = le(reply).getInt(offset+1);
            offset += 5;
            if (length < 0 || length > reply.length-offset) throw new IOException("Invalid MT5 auth extension length");
            if (tag == 28) {
                if (extension.length != 0) throw new IOException("Duplicate MT5 extension 28");
                extension = Arrays.copyOfRange(reply, offset, offset+length);
            }
            offset += length;
        }
        return new Session(build, challenge, buildTable(digest, Arrays.copyOfRange(reply, 0xe0, 0x1e0)), extension);
    }

    static void validate(long login, String password) throws IOException {
        if (login == 0 || password == null || password.isEmpty() || password.length()>32 || password.indexOf(0)>=0)
            throw new IOException("MT5 requires a nonzero login and a password of 1-32 UTF-16 code units");
        for (int i=0; i<password.length(); i++) {
            char c = password.charAt(i);
            if (Character.isHighSurrogate(c)) {
                if (++i == password.length() || !Character.isLowSurrogate(password.charAt(i)))
                    throw new IOException("Invalid UTF-16 password");
            } else if (Character.isLowSurrogate(c)) throw new IOException("Invalid UTF-16 password");
        }
    }
    static void checkStatus(byte[] reply, String phase) throws IOException {
        if (reply.length < 12) throw new IOException("Truncated MT5 " + phase + " status");
        long status = Integer.toUnsignedLong(le(reply).getInt(8));
        if (status != 0) throw new IOException("MT5 " + phase + " rejected: status=" + status);
    }
    static byte[] readReply(InputStream input, int type, int sequence) throws IOException {
        byte[] header = readFully(input, 9);
        ByteBuffer b = le(header);
        if ((header[0]&255)!=type || Short.toUnsignedInt(b.getShort(5))!=sequence || b.getShort(7)!=2)
            throw new IOException("Unexpected MT5 handshake type, sequence or flags");
        int length = b.getInt(1);
        if (length < 0 || length > MAX_FRAME) throw new IOException("MT5 frame exceeds size limit");
        return bootstrap(readFully(input, length), false);
    }
    static byte[] readFully(InputStream input, int size) throws IOException {
        byte[] data = new byte[size]; new DataInputStream(input).readFully(data); return data;
    }
    static void writeFrame(OutputStream output, int type, int sequence, byte[] body) throws IOException {
        byte[] header = new byte[9];
        le(header).put((byte)type).putInt(body.length).putShort((short)sequence).putShort((short)2);
        output.write(header); output.write(body); output.flush();
    }
    static byte[] bootstrap(byte[] data, boolean outbound) {
        byte[] result = new byte[data.length]; byte previous = 0;
        for (int i=0; i<data.length; i++) {
            result[i] = (byte)(data[i] ^ (byte)(previous + MASK[i&15]));
            previous = outbound ? result[i] : data[i];
        }
        return result;
    }
    static byte[] passwordDigest(long login, String password) {
        return hash("SHA-256", le(new byte[8]).putLong(login).array(), (password+"MQ").getBytes(StandardCharsets.UTF_16LE));
    }
    static byte[] legacyDigest(long login, String password) {
        byte[] pass = password.getBytes(StandardCharsets.UTF_16LE);
        return hash("MD5", le(new byte[8]).putLong(login).array(), Arrays.copyOf(pass, Math.min(32,pass.length)),
            "MQ".getBytes(StandardCharsets.UTF_16LE));
    }
    // MD5 compression with a password-derived initial state; this is not MD5(digest || challenge).
    static byte[] legacyProof(byte[] digest, byte[] challenge) {
        if (digest.length!=16 || challenge.length!=16) throw new IllegalArgumentException("Expected 16-byte legacy material");
        ByteBuffer state = le(digest), block = le(new byte[64]);
        block.put(challenge).put((byte)0x80); block.putLong(56, 128);
        int a=state.getInt(0), b=state.getInt(4), c=state.getInt(8), d=state.getInt(12);
        int aa=a, bb=b, cc=c, dd=d;
        int[][] shifts = {{7,12,17,22},{5,9,14,20},{4,11,16,23},{6,10,15,21}};
        for (int i=0; i<64; i++) {
            int group=i/16, mix, index;
            switch(group) {
                case 0: mix=(b&c)|(~b&d); index=i; break;
                case 1: mix=(d&b)|(~d&c); index=(5*i+1)%16; break;
                case 2: mix=b^c^d; index=(3*i+5)%16; break;
                default: mix=c^(b|~d); index=(7*i)%16;
            }
            int k=(int)(long)(Math.abs(Math.sin(i+1))*4294967296.0);
            int next=b+Integer.rotateLeft(a+mix+k+block.getInt(index*4),shifts[group][i%4]);
            a=d; d=c; c=b; b=next;
        }
        return le(new byte[16]).putInt(aa+a).putInt(bb+b).putInt(cc+c).putInt(dd+d).array();
    }
    static byte[] buildTable(byte[] digest, byte[] seed) throws IOException {
        try {
            Cipher aes=Cipher.getInstance("AES/CBC/NoPadding");
            aes.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(digest,"AES"), new IvParameterSpec(new byte[16]));
            return aes.doFinal(seed);
        } catch (GeneralSecurityException ex) { throw new IOException("Cannot initialize MT5 session cipher",ex); }
    }
    static byte[] hash(String algorithm, byte[]... parts) {
        try {
            MessageDigest md=MessageDigest.getInstance(algorithm);
            for(byte[] part:parts) md.update(part);
            return md.digest();
        } catch (NoSuchAlgorithmException ex) { throw new IllegalStateException(ex); }
    }
    static ByteBuffer le(byte[] bytes) { return ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN); }
    static byte[] random(int size) { byte[] data=new byte[size]; RANDOM.nextBytes(data); return data; }
    static byte[] hex(String text) { return java.util.HexFormat.of().parseHex(text); }
}
