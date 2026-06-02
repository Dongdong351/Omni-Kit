package com.omnikit.mfa.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import org.apache.commons.codec.binary.Base32;
import org.springframework.stereotype.Component;

@Component
public class MfaRecoveryCodes {

    private static final int CODE_BYTES = 10;
    private static final SecureRandom SECURE_RANDOM = new SecureRandom();

    private final Base32 base32 = new Base32();

    public List<GeneratedCode> generate(int count) {
        List<GeneratedCode> codes = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            String plain = generatePlainCode();
            codes.add(new GeneratedCode(plain, hash(plain)));
        }
        return codes;
    }

    public String hash(String code) {
        String normalized = normalize(code);
        if (normalized == null) {
            return null;
        }
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(digest.digest(normalized.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to hash MFA recovery code", e);
        }
    }

    public String normalize(String code) {
        if (code == null || code.isBlank()) {
            return null;
        }
        String raw = code.toUpperCase()
                .replace("-", "")
                .replace(" ", "")
                .trim();
        if (!raw.matches("[A-Z2-7]{16}")) {
            return null;
        }
        return raw.substring(0, 4) + "-"
                + raw.substring(4, 8) + "-"
                + raw.substring(8, 12) + "-"
                + raw.substring(12, 16);
    }

    private String generatePlainCode() {
        byte[] bytes = new byte[CODE_BYTES];
        SECURE_RANDOM.nextBytes(bytes);
        String encoded = base32.encodeToString(bytes).replace("=", "");
        return encoded.substring(0, 4) + "-"
                + encoded.substring(4, 8) + "-"
                + encoded.substring(8, 12) + "-"
                + encoded.substring(12, 16);
    }

    public record GeneratedCode(String plain, String hash) {
    }
}
