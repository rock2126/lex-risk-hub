package org.trade.market.mt5;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.util.Arrays;

/** Negotiated 0/1 terminal profile, verified against a build 5660 endpoint.
 * A legacy server must prove possession of the password-derived key before its session is used. */
final class LegacyAuth {
    static final int MINIMUM_BUILD = 5660;

    static NativeAuth.Session authenticate(InputStream input, OutputStream output,
                                           long login, String password) throws IOException {
        NativeAuth.validate(login, password);
        byte[] hello = new byte[34];
        hello[0] = NativeAuth.random(1)[0];
        hello[1] = 4;
        NativeAuth.le(hello).putShort(2, (short)NativeAuth.CLIENT_BUILD)
            .putShort(4, (short)20813).putLong(6, login);
        byte[] instance = NativeAuth.random(16);
        instance[0] = 0;
        for (int i = 1; i < instance.length; i++) instance[0] += instance[i];
        System.arraycopy(instance, 0, hello, 14, instance.length);
        NativeAuth.writeFrame(output, 0, 0, NativeAuth.bootstrap(hello, true));
        byte[] negotiation = NativeAuth.readReply(input, 0, 0);
        if (negotiation.length != 32) throw new IOException("Invalid MT5 initial negotiation length");
        int status = NativeAuth.le(negotiation).getInt(2);
        int build = Short.toUnsignedInt(NativeAuth.le(negotiation).getShort(6));
        if (status == 1035 && build >= NativeAuth.MINIMUM_BUILD)
            return NativeAuth.authenticateExtended(input, output, login, password, instance);
        if (status != 0) throw new IOException("MT5 initial negotiation rejected: status=" + Integer.toUnsignedLong(status));
        if (build < MINIMUM_BUILD || build >= NativeAuth.MINIMUM_BUILD)
            throw new IOException("Unsupported MT5 legacy server build=" + build);

        byte[] challenge = Arrays.copyOfRange(negotiation, 8, 24);
        byte[] digest = NativeAuth.legacyDigest(login, password);
        byte[] clientChallenge = NativeAuth.random(16);
        byte[] proof = NativeAuth.random(34);
        System.arraycopy(NativeAuth.legacyProof(digest, challenge), 0, proof, 2, 16);
        System.arraycopy(clientChallenge, 0, proof, 18, 16);
        NativeAuth.writeFrame(output, 1, 1, NativeAuth.bootstrap(proof, true));
        byte[] reply = NativeAuth.readReply(input, 1, 1);
        if (reply.length < 44) throw new IOException("Truncated MT5 legacy authentication reply");
        status = NativeAuth.le(reply).getInt(4);
        if (status != 0) throw new IOException("MT5 legacy authentication rejected: status=" + Integer.toUnsignedLong(status));
        if (!MessageDigest.isEqual(NativeAuth.legacyProof(digest, clientChallenge), Arrays.copyOfRange(reply, 28, 44)))
            throw new IOException("MT5 legacy server proof authentication failed");

        byte[] seed = null, extension28 = null;
        for (int offset = 44; offset < reply.length;) {
            if (reply.length - offset < 5) throw new IOException("Truncated MT5 legacy extension header");
            int tag = reply[offset] & 255, size = NativeAuth.le(reply).getInt(offset + 1);
            offset += 5;
            if (size < 0 || size > reply.length - offset) throw new IOException("Invalid MT5 legacy extension length");
            if (tag == 7) {
                if (seed != null || size != 256) throw new IOException("Invalid MT5 legacy session table seed");
                seed = Arrays.copyOfRange(reply, offset, offset + size);
            } else if (tag == 28) {
                if (extension28 != null) throw new IOException("Duplicate MT5 legacy extension 28");
                extension28 = Arrays.copyOfRange(reply, offset, offset + size);
            }
            offset += size;
        }
        if (seed == null || extension28 == null || extension28.length == 0)
            throw new IOException("Missing MT5 legacy session material");
        return new NativeAuth.Session(build, Short.toUnsignedInt(NativeAuth.le(reply).getShort(24)),
            Short.toUnsignedInt(NativeAuth.le(reply).getShort(26)), 2,
            challenge, NativeAuth.buildTable(digest, seed), extension28);
    }
}
