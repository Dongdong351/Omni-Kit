package com.omnikit.mfa.service;

import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.security.UuidGenerator;
import com.omnikit.mfa.crypto.MfaCrypto;
import com.omnikit.mfa.dto.ConfirmTotpRequest;
import com.omnikit.mfa.dto.ConfirmTotpResponse;
import com.omnikit.mfa.dto.MfaFactorListResponse;
import com.omnikit.mfa.dto.MfaFactorResponse;
import com.omnikit.mfa.dto.RotateRecoveryCodesResponse;
import com.omnikit.mfa.dto.SetupTotpRequest;
import com.omnikit.mfa.dto.SetupTotpResponse;
import com.omnikit.mfa.entity.MfaFactor;
import com.omnikit.mfa.entity.MfaRecoveryCode;
import com.omnikit.mfa.repository.MfaFactorRepository;
import com.omnikit.mfa.repository.MfaRecoveryCodeRepository;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** AUTH-013~017 — admin TOTP MFA management. */
@Service
@RequiredArgsConstructor
public class MfaService {

    private static final int RECOVERY_CODE_COUNT = 10;

    private final MfaFactorRepository factorRepository;
    private final MfaRecoveryCodeRepository recoveryCodeRepository;
    private final MfaCrypto mfaCrypto;
    private final MfaTotp mfaTotp;
    private final MfaRecoveryCodes recoveryCodes;

    @Transactional(readOnly = true)
    public MfaFactorListResponse listFactors(AuthPrincipal me) {
        requireAdmin(me);
        List<MfaFactorResponse> factors = factorRepository.findAllByUserIdOrderByCreatedAtDesc(me.userId())
                .stream()
                .map(this::toResponse)
                .toList();
        return new MfaFactorListResponse(factors);
    }

    @Transactional
    public SetupTotpResponse setupTotp(AuthPrincipal me, SetupTotpRequest req) {
        requireAdmin(me);
        String secret = mfaTotp.generateSecret();
        MfaFactor factor = factorRepository.save(new MfaFactor(
                UuidGenerator.v7(),
                me.userId(),
                mfaCrypto.encrypt(secret),
                blankToDefault(req == null ? null : req.displayName(), "Omni-Kit TOTP")));

        return new SetupTotpResponse(
                factor.getMfaFactorId().toString(),
                otpauthUri(me, secret),
                secret);
    }

    @Transactional
    public ConfirmTotpResponse confirmTotp(AuthPrincipal me, ConfirmTotpRequest req) {
        requireAdmin(me);
        MfaFactor factor = factorRepository.findByMfaFactorIdAndUserId(parseUuid(req.factorId()), me.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.MFA_003));
        if (factor.isActive()) {
            throw new DomainException(ErrorCode.MFA_003, "MFA factor already enabled");
        }

        String secret = mfaCrypto.decrypt(factor.getSecretEncrypted());
        MfaTotp.Match match = mfaTotp.verify(secret, req.code(), factor.getLastUsedCounter());
        if (!match.success()) {
            throw new DomainException(ErrorCode.MFA_001);
        }
        factor.activate(OffsetDateTime.now(), match.counter());

        return new ConfirmTotpResponse(factor.getMfaFactorId().toString(), true);
    }

    @Transactional
    public void removeFactor(AuthPrincipal me, UUID factorId) {
        requireAdmin(me);
        MfaFactor factor = factorRepository.findByMfaFactorIdAndUserId(factorId, me.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.MFA_003));
        if (factor.isActive()
                && !factorRepository.existsByUserIdAndEnabledTrueAndMfaFactorIdNot(
                        me.userId(), factor.getMfaFactorId())) {
            throw new DomainException(ErrorCode.MFA_004);
        }

        factorRepository.delete(factor);
        if (factorRepository.countByUserIdAndEnabledTrue(me.userId()) == 0) {
            recoveryCodeRepository.deleteAllByUserId(me.userId());
        }

        // TODO: user_log INSERT (log_type='MFA', title='MFA_FACTOR_REMOVE', severity='INFO')
    }

    @Transactional
    public RotateRecoveryCodesResponse rotateRecoveryCodes(AuthPrincipal me) {
        requireAdmin(me);
        if (!factorRepository.existsByUserIdAndEnabledTrue(me.userId())) {
            throw new DomainException(ErrorCode.MFA_003, "active TOTP factor required");
        }

        recoveryCodeRepository.deleteAllByUserIdAndUsedAtIsNull(me.userId());
        List<MfaRecoveryCodes.GeneratedCode> generated = recoveryCodes.generate(RECOVERY_CODE_COUNT);
        recoveryCodeRepository.saveAll(generated.stream()
                .map(code -> new MfaRecoveryCode(UuidGenerator.v7(), me.userId(), code.hash()))
                .toList());

        // TODO: user_log INSERT (log_type='MFA', title='MFA_RECOVERY_ROTATE', severity='INFO')
        return new RotateRecoveryCodesResponse(generated.stream()
                .map(MfaRecoveryCodes.GeneratedCode::plain)
                .toList());
    }

    private MfaFactorResponse toResponse(MfaFactor factor) {
        return new MfaFactorResponse(
                factor.getMfaFactorId().toString(),
                factor.getFactorType(),
                factor.getDisplayName(),
                factor.isEnabled(),
                factor.getCreatedAt(),
                factor.getLastUsedAt());
    }

    private String otpauthUri(AuthPrincipal me, String secret) {
        String label = encode("Omni-Kit:" + me.siteCode() + "-" + me.employeeNumber());
        String issuer = encode("Omni-Kit");
        return "otpauth://totp/" + label
                + "?secret=" + secret
                + "&issuer=" + issuer
                + "&algorithm=SHA1"
                + "&digits=6"
                + "&period=30";
    }

    private String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8).replace("+", "%20");
    }

    private UUID parseUuid(String value) {
        try {
            return UUID.fromString(value);
        } catch (IllegalArgumentException e) {
            throw new DomainException(ErrorCode.MFA_003, "invalid MFA factor id");
        }
    }

    private String blankToDefault(String value, String fallback) {
        return value == null || value.isBlank() ? fallback : value.trim();
    }

    private void requireAdmin(AuthPrincipal me) {
        if (!me.isAdmin()) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
    }
}
