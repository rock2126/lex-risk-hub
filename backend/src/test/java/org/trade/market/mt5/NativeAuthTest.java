package org.trade.market.mt5;

import java.io.*;
import java.util.Arrays;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class NativeAuthTest {
    @Test void matchesIndependentPortexaVectorsWithUnicodeAndLegacyTruncation() {
        String password="投资者🔑Password123456789";
        byte[] legacy=NativeAuth.legacyDigest(12345678,password);
        assertArrayEquals(NativeAuth.hex("9b887770b30db083f7a9299d9e142f83784953cbbfbad3e9d85e8b6156f93bf9"), NativeAuth.passwordDigest(12345678,password));
        assertArrayEquals(NativeAuth.hex("9787d3fe9bdfc7b9764bbea33740a5df"),legacy);
        assertArrayEquals(NativeAuth.hex("49fdaa9580b74920cde4752186aae550"),NativeAuth.legacyProof(legacy,NativeAuth.hex("000102030405060708090a0b0c0d0e0f")));
    }
    @Test void sessionTableMatchesAes256CbcKnownVector() throws Exception {
        byte[] key=NativeAuth.hex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4");
        byte[] plain=NativeAuth.hex("6bc1bee22e409f96e93d7e117393172a");
        // NIST first block with zero IV, independently computed with openssl.
        assertArrayEquals(NativeAuth.hex("f3eed1bdb5d2a03c064b5a7e3db181f8"),NativeAuth.buildTable(key,plain));
    }
    @Test void rejectsInvalidCredentialsAndFramesBeforeAllocatingPayload() {
        for(String password:new String[]{"", "x".repeat(33), "a\0b", "\ud800"})
            assertThrows(IOException.class,()->NativeAuth.validate(1,password));
        byte[] header=new byte[9]; NativeAuth.le(header).put((byte)251).putInt(Integer.MAX_VALUE).putShort((short)1).putShort((short)2);
        assertThrows(IOException.class,()->NativeAuth.readReply(new ByteArrayInputStream(header),251,1));
        header[5]=2;
        assertThrows(IOException.class,()->NativeAuth.readReply(new ByteArrayInputStream(header),251,1));
    }
    @Test void rollingStateSurvivesFrameAndTableBoundaries() {
        byte[] table=new byte[256]; for(int i=0;i<table.length;i++) table[i]=(byte)i;
        PackEncrypt encoder=new PackEncrypt(table); PackDecrypt decoder=new PackDecrypt(table);
        for(int size:new int[]{0,1,255,3,1024}) {
            byte[] plain=new byte[size]; Arrays.fill(plain,(byte)0x91);
            OutBuf buffer=new OutBuf(plain); buffer.CreateHeader((byte)10,3,false); encoder.EncryptPacket(buffer);
            assertArrayEquals(plain,decoder.Decrypt(Arrays.copyOfRange(buffer.ToArray(),9,9+size)));
        }
    }
    @Test void compressedDecodeMatchesPortexaAndPreservesFollowingFrameState() {
        byte[] table=new byte[256]; for(int i=0;i<256;i++) table[i]=(byte)i;
        PackDecrypt decoder=new PackDecrypt(table);
        assertArrayEquals(NativeAuth.hex("0010100060706070e0f0d0"), decoder.Decrypt(NativeAuth.hex("001102136415161798192a"),true));
        assertArrayEquals(NativeAuth.hex("dae4f2"),decoder.Decrypt(NativeAuth.hex("010203")));
    }
}
