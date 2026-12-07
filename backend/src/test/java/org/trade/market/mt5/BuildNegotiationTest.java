package org.trade.market.mt5;

import java.io.*;
import java.net.*;
import java.util.Arrays;
import java.util.concurrent.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

class BuildNegotiationTest {
    @Test void authenticatesOverNativeTcpAndSendsEncryptedSync() throws Exception { runPeer("success"); }
    @ParameterizedTest @ValueSource(strings={"old-build","status","bad-proof","short-reply","malformed-extension","wrong-sequence"})
    void closesConnectionOnRejectedAuthentication(String mode) throws Exception { runPeer(mode); }

    private static void assertClosed(InputStream input) throws IOException {
        try { assertEquals(-1,input.read()); }
        catch(SocketException reset) { /* Closing with unread rejected payload may send TCP RST. */ }
    }
    private void runPeer(String mode) throws Exception {
        try(ServerSocket server=new ServerSocket(0,1,InetAddress.getLoopbackAddress())) {
            server.setSoTimeout(5000);
            FutureTask<Void> task=new FutureTask<>(()->{
                try(Socket peer=server.accept()) {
                    peer.setSoTimeout(5000);
                    InputStream input=peer.getInputStream(); OutputStream output=peer.getOutputStream();
                    byte[] hello=NativeAuth.readReply(input,251,1);
                    assertEquals(128,hello.length); assertEquals(4,hello[8]);
                    assertEquals(6300,NativeAuth.le(hello).getShort(10)); assertEquals(123,NativeAuth.le(hello).getLong(16));
                    byte[] challenge=new byte[102]; NativeAuth.le(challenge).putShort(12,(short)(mode.equals("old-build")?5000:6230));
                    Arrays.fill(challenge,14,30,(byte)0x77);
                    if(mode.equals("status")) NativeAuth.le(challenge).putInt(8,1035);
                    NativeAuth.writeFrame(output,251,mode.equals("wrong-sequence")?4:1,NativeAuth.bootstrap(challenge,true));
                    if(Arrays.asList("old-build","status","wrong-sequence").contains(mode)) { assertClosed(input); return null; }
                    byte[] proof=NativeAuth.readReply(input,252,2);
                    byte[] digest=NativeAuth.passwordDigest(123,"testPassword");
                    assertArrayEquals(NativeAuth.hash("SHA-256",digest,Arrays.copyOfRange(challenge,14,30)),Arrays.copyOfRange(proof,24,56));
                    assertArrayEquals(NativeAuth.legacyProof(NativeAuth.legacyDigest(123,"testPassword"),Arrays.copyOfRange(challenge,14,30)),Arrays.copyOfRange(proof,8,24));
                    byte[] reply=new byte[985+24];
                    System.arraycopy(NativeAuth.hash("SHA-256",digest,Arrays.copyOfRange(proof,56,72)),0,reply,64,32);
                    reply[980]=28; NativeAuth.le(reply).putInt(981,24);
                    if(mode.equals("bad-proof")) reply[64]^=1;
                    if(mode.equals("short-reply")) reply=Arrays.copyOf(reply,100);
                    if(mode.equals("malformed-extension")) NativeAuth.le(reply).putInt(981,9999);
                    // Fragment both header and payload to exercise TCP readFully behavior.
                    ByteArrayOutputStream wire=new ByteArrayOutputStream();
                    NativeAuth.writeFrame(wire,252,2,NativeAuth.bootstrap(reply,true));
                    for(byte value:wire.toByteArray()) output.write(value);
                    output.flush();
                    if(!mode.equals("success")) { assertClosed(input); return null; }
                    byte[] header=NativeAuth.readFully(input,9);
                    assertEquals(12,header[0]); assertEquals(3,NativeAuth.le(header).getShort(5));
                    byte[] body=NativeAuth.readFully(input,NativeAuth.le(header).getInt(1));
                    byte[] plain=new PackDecrypt(NativeAuth.buildTable(digest,new byte[256])).Decrypt(body);
                    assertEquals(0x22,plain[0]); assertEquals(0x3fc,NativeAuth.le(plain).getLong(5));
                    int offset=0; boolean confirmation=false;
                    while(offset<plain.length) {
                        int tag=plain[offset]&255, length=NativeAuth.le(plain).getInt(offset+1); offset+=5;
                        if(tag==0x58) {
                            assertEquals(42L^NativeAuth.le(challenge).getLong(14)^123^6300,NativeAuth.le(plain).getLong(offset));
                            confirmation=true;
                        }
                        offset+=length;
                    }
                    assertTrue(confirmation);
                }
                return null;
            });
            Thread thread=new Thread(task); thread.setDaemon(true); thread.start();
            MT5API client=new MT5API(123,"testPassword",server.getInetAddress().getHostAddress(),server.getLocalPort());
            client.ChallengeSolver=challenge->42;
            try {
                if(mode.equals("success")) client.Connection.Login(false,client.Log);
                else assertThrows(IOException.class,()->client.Connection.Login(false,client.Log));
                task.get(10,TimeUnit.SECONDS);
            } finally { client.Connection.Close(); }
        }
    }
}
