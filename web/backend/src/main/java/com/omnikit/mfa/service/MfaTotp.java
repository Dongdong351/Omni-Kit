package com.omnikit.mfa.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import dev.samstevens.totp.code.DefaultCodeGenerator;
import dev.samstevens.totp.code.HashingAlgorithm;
import dev.samstevens.totp.secret.DefaultSecretGenerator;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import org.springframework.stereotype.Component;

@Component
public class MfaTotp {

    private static final int PERIOD_SECONDS = 30;
    private static final int ALLOWED_WINDOW = 1;

    private final DefaultSecretGenerator secretGenerator = new DefaultSecretGenerator();
    private final DefaultCodeGenerator codeGenerator = new DefaultCodeGenerator(HashingAlgorithm.SHA1, 6);

    public String generateSecret() {
        return secretGenerator.generate();
    }

    public Match verify(String secret, String code, int lastUsedCounter) {
        String normalized = normalizeCode(code);
        if (normalized == null) {
            return Match.failed();
        }

        long currentCounter = Instant.now().getEpochSecond() / PERIOD_SECONDS;
        for (long counter = currentCounter - ALLOWED_WINDOW; counter <= currentCounter + ALLOWED_WINDOW; counter++) {
            if (counter <= lastUsedCounter) {
                continue;
            }
            if (constantTimeEquals(expectedCode(secret, counter), normalized)) {
                return Match.success(Math.toIntExact(counter));
            }
        }
        return Match.failed();
    }

    private String expectedCode(String secret, long counter) {
        try {
            return codeGenerator.generate(secret, counter);
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to generate TOTP code", e);
        }
    }

    private String normalizeCode(String code) {
        if (code == null) {
            return null;
        }
        String trimmed = code.trim();
        return trimmed.matches("\\d{6}") ? trimmed : null;
    }

    private boolean constantTimeEquals(String expected, String actual) {
        return MessageDigest.isEqual(
                expected.getBytes(StandardCharsets.UTF_8),
                actual.getBytes(StandardCharsets.UTF_8));
    }

    public record Match(boolean success, int counter) {
        static Match success(int counter) {
            return new Match(true, counter);
        }

        static Match failed() {
            return new Match(false, 0);
        }
    }
}
