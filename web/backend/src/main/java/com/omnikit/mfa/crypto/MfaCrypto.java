package com.omnikit.mfa.crypto;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtProperties;
import com.omnikit.mfa.config.MfaProperties;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Component;

@Component
@EnableConfigurationProperties(MfaProperties.class)
public class MfaCrypto {

    private static final int IV_BYTES = 12;
    private static final int TAG_BITS = 128;

    private final SecureRandom secureRandom = new SecureRandom();
    private final byte[] key;

    public MfaCrypto(MfaProperties mfaProperties, JwtProperties jwtProperties) {
        this.key = resolveKey(mfaProperties.encryptionKey(), jwtProperties.secret());
    }

    public String encrypt(String plainText) {
        try {
            byte[] iv = new byte[IV_BYTES];
            secureRandom.nextBytes(iv);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(TAG_BITS, iv));
            byte[] cipherText = cipher.doFinal(plainText.getBytes(StandardCharsets.UTF_8));
            return Base64.getEncoder().encodeToString(ByteBuffer.allocate(iv.length + cipherText.length)
                    .put(iv)
                    .put(cipherText)
                    .array());
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to encrypt MFA secret", e);
        }
    }

    public String decrypt(String encrypted) {
        try {
            byte[] combined = Base64.getDecoder().decode(encrypted);
            byte[] iv = Arrays.copyOfRange(combined, 0, IV_BYTES);
            byte[] cipherText = Arrays.copyOfRange(combined, IV_BYTES, combined.length);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(TAG_BITS, iv));
            return new String(cipher.doFinal(cipherText), StandardCharsets.UTF_8);
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to decrypt MFA secret", e);
        }
    }

    private byte[] resolveKey(String configured, String jwtSecret) {
        if (configured != null && !configured.isBlank()) {
            byte[] base64 = tryDecodeBase64(configured.trim());
            if (base64.length == 32) {
                return base64;
            }
            byte[] utf8 = configured.getBytes(StandardCharsets.UTF_8);
            if (utf8.length == 32) {
                return utf8;
            }
            return sha256(utf8);
        }
        return sha256(jwtSecret.getBytes(StandardCharsets.UTF_8));
    }

    private byte[] tryDecodeBase64(String value) {
        try {
            return Base64.getDecoder().decode(value);
        } catch (IllegalArgumentException ignored) {
            try {
                return Base64.getUrlDecoder().decode(value);
            } catch (IllegalArgumentException ignoredAgain) {
                return new byte[0];
            }
        }
    }

    private byte[] sha256(byte[] input) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(input);
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to derive MFA key", e);
        }
    }
}
