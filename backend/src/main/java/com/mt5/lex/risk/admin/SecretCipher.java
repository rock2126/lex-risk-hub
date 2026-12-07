package com.mt5.lex.risk.admin;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

@Component
public class SecretCipher {
  private final SecretKeySpec key;
  private final SecureRandom random = new SecureRandom();

  public SecretCipher(@Value("${LEX_SECRET_KEY:${FINCTRA_SECRET_KEY:}}") String value) {
    if (value.isBlank()) {
      key = null;
      return;
    }
    byte[] raw = Base64.getDecoder().decode(value);
    if (raw.length != 32)
      throw new IllegalArgumentException("FINCTRA_SECRET_KEY must encode 32 bytes");
    key = new SecretKeySpec(raw, "AES");
  }

  public String encrypt(String value, String purpose) {
    byte[] nonce = new byte[12];
    random.nextBytes(nonce);
    byte[] data =
        crypt(Cipher.ENCRYPT_MODE, nonce, value.getBytes(StandardCharsets.UTF_8), purpose);
    return Base64.getEncoder()
        .encodeToString(
            ByteBuffer.allocate(nonce.length + data.length).put(nonce).put(data).array());
  }

  public String decrypt(String token, String purpose) {
    if (token == null) return null;
    var buffer = ByteBuffer.wrap(Base64.getDecoder().decode(token));
    byte[] nonce = new byte[12];
    buffer.get(nonce);
    byte[] data = new byte[buffer.remaining()];
    buffer.get(data);
    return new String(crypt(Cipher.DECRYPT_MODE, nonce, data, purpose), StandardCharsets.UTF_8);
  }

  private byte[] crypt(int operation, byte[] nonce, byte[] data, String purpose) {
    if (key == null)
      throw new ResponseStatusException(
          HttpStatus.SERVICE_UNAVAILABLE, "Secret encryption key is not configured");
    try {
      var cipher = Cipher.getInstance("AES/GCM/NoPadding");
      cipher.init(operation, key, new GCMParameterSpec(128, nonce));
      cipher.updateAAD(purpose.getBytes(StandardCharsets.UTF_8));
      return cipher.doFinal(data);
    } catch (GeneralSecurityException e) {
      throw new IllegalStateException("Cannot access stored secret", e);
    }
  }
}
