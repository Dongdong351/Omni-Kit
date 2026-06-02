package com.omnikit.auth.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.alert.service.AlertService;
import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.dto.WebAuthnAuthenticationOptionsRequest;
import com.omnikit.auth.dto.WebAuthnAuthenticationOptionsResponse;
import com.omnikit.auth.dto.WebAuthnAuthenticationVerifyRequest;
import com.omnikit.auth.dto.WebAuthnRegistrationOptionsRequest;
import com.omnikit.auth.dto.WebAuthnRegistrationOptionsResponse;
import com.omnikit.auth.dto.WebAuthnRegistrationResponse;
import com.omnikit.auth.dto.WebAuthnRegistrationVerifyRequest;
import com.omnikit.auth.entity.LoginSession;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserGroup;
import com.omnikit.auth.repository.LoginSessionRepository;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.webauthn.DeviceCredentialRepository;
import com.omnikit.auth.webauthn.WebAuthnChallengeStore;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.common.security.UuidGenerator;
import com.omnikit.device.dto.ClientDeviceResponse;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.device.repository.DeviceRepository;
import com.omnikit.site.entity.Group;
import com.omnikit.site.entity.Site;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import com.omnikit.websocket.SessionKicker;
import com.yubico.webauthn.AssertionRequest;
import com.yubico.webauthn.AssertionResult;
import com.yubico.webauthn.FinishAssertionOptions;
import com.yubico.webauthn.FinishRegistrationOptions;
import com.yubico.webauthn.RegistrationResult;
import com.yubico.webauthn.RelyingParty;
import com.yubico.webauthn.StartAssertionOptions;
import com.yubico.webauthn.StartRegistrationOptions;
import com.yubico.webauthn.data.PublicKeyCredential;
import com.yubico.webauthn.data.PublicKeyCredentialCreationOptions;
import com.yubico.webauthn.data.UserIdentity;
import com.yubico.webauthn.exception.AssertionFailedException;
import com.yubico.webauthn.exception.RegistrationFailedException;
import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** AUTH-019/020/021/022 — WebAuthn registration and authentication. */
@Service
@RequiredArgsConstructor
@Slf4j
public class WebAuthnService {

    private static final String APPROVAL_GUIDE =
            "사이트 관리자(admin)에게 위 정보를 보여주고 화이트리스트 승인을 요청하세요.";
    private static final SecureRandom SECURE_RANDOM = new SecureRandom();

    private final RelyingParty relyingParty;
    private final WebAuthnChallengeStore challengeStore;
    private final ObjectMapper objectMapper;
    private final DeviceRepository deviceRepository;
    private final SiteRepository siteRepository;
    private final UserRepository userRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;
    private final LoginSessionRepository loginSessionRepository;
    private final JwtTokenProvider jwtTokenProvider;
    private final AccessTokenDenylist accessTokenDenylist;
    private final SessionKicker sessionKicker;
    private final AlertService alertService;

    @Transactional(readOnly = true)
    public WebAuthnRegistrationOptionsResponse registrationOptions(
            WebAuthnRegistrationOptionsRequest req, AuthPrincipal me) {
        UUID deviceId = UuidGenerator.v7();
        String deviceName = blankToDefault(req.deviceName(), "Omni-Kit device");
        DeviceType deviceType = req.deviceType() == null ? DeviceType.PC : req.deviceType();
        String username = me.siteCode() + "-" + deviceName;

        UserIdentity user = UserIdentity.builder()
                .name(username)
                .displayName(deviceName)
                .id(DeviceCredentialRepository.bytesFromUuid(deviceId))
                .build();

        PublicKeyCredentialCreationOptions options = relyingParty.startRegistration(
                StartRegistrationOptions.builder()
                        .user(user)
                        .timeout(60_000)
                        .build());

        String challengeId = challengeStore.saveRegistration(me.userId(),
                new WebAuthnChallengeStore.RegistrationChallenge(
                        null,
                        writeOptions(options),
                        me.userId(),
                        me.siteId(),
                        me.siteCode(),
                        deviceId,
                        req.installId(),
                        deviceName,
                        deviceType.name()));

        return new WebAuthnRegistrationOptionsResponse(challengeId, browserPublicKey(options));
    }

    @Transactional
    public WebAuthnRegistrationResponse registrationVerify(
            WebAuthnRegistrationVerifyRequest req, AuthPrincipal me) {
        WebAuthnChallengeStore.RegistrationChallenge challenge =
                challengeStore.consumeRegistration(me.userId(), req.challengeId());
        PublicKeyCredentialCreationOptions request = readRegistrationOptions(challenge.requestJson());

        RegistrationResult result;
        try {
            result = relyingParty.finishRegistration(FinishRegistrationOptions.builder()
                    .request(request)
                    .response(PublicKeyCredential.parseRegistrationResponseJson(writeJson(req.credential())))
                    .build());
        } catch (RegistrationFailedException e) {
            throw new DomainException(ErrorCode.AUTH_024, "WebAuthn attestation invalid", e);
        } catch (Exception e) {
            throw new DomainException(ErrorCode.AUTH_024, "WebAuthn registration response invalid", e);
        }

        String credentialId = result.getKeyId().getId().getBase64Url();
        if (deviceRepository.findByWebauthnCredentialId(credentialId).isPresent()) {
            throw new DomainException(ErrorCode.AUTH_025);
        }

        Device device = upsertPendingDevice(req, challenge, me, result, credentialId);
        if (device.getStatus() == DeviceStatus.PENDING) {
            User registrant = userRepository.findById(me.userId())
                    .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
            alertService.notifyAdminsOfPendingDevice(device, registrant, req.message());
        }

        // TODO: user_log INSERT (log_type='DEVICE', title='WEBAUTHN_REGISTER', severity='INFO')
        return new WebAuthnRegistrationResponse(
                device.getDeviceId().toString(),
                device.getSiteId().toString(),
                challenge.siteCode(),
                mask(credentialId),
                device.getDeviceName(),
                device.getDeviceType().name(),
                device.getStatus().name(),
                device.getCreatedAt(),
                APPROVAL_GUIDE);
    }

    @Transactional(readOnly = true)
    public WebAuthnAuthenticationOptionsResponse authenticationOptions(WebAuthnAuthenticationOptionsRequest req) {
        Site site = siteRepository.findBySiteCode(req.siteCode())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
        User user = userRepository.findBySiteIdAndEmployeeNumber(site.getSiteId(), req.employeeNumber())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
        if (!user.getStatus().canLogin()) {
            throw new DomainException(ErrorCode.AUTH_001);
        }

        AssertionRequest assertionRequest = relyingParty.startAssertion(StartAssertionOptions.builder()
                .username("site:" + site.getSiteId())
                .timeout(60_000)
                .build());

        String challengeId = challengeStore.saveAuthentication(
                new WebAuthnChallengeStore.AuthenticationChallenge(
                        null,
                        writeAssertionRequest(assertionRequest),
                        user.getUserId(),
                        site.getSiteId(),
                        site.getSiteCode(),
                        site.getName(),
                        user.getEmployeeNumber(),
                        user.getAuthority().name(),
                        user.getName()));

        return new WebAuthnAuthenticationOptionsResponse(
                challengeId,
                browserPublicKey(assertionRequest));
    }

    @Transactional
    public AuthenticationResult authenticationVerify(
            WebAuthnAuthenticationVerifyRequest req, HttpServletRequest servletRequest) {
        WebAuthnChallengeStore.AuthenticationChallenge challenge =
                challengeStore.consumeAuthentication(req.challengeId());
        AssertionRequest assertionRequest = readAssertionRequest(challenge.requestJson());

        PublicKeyCredential<?, ?> parsedCredential = parseAssertionCredential(req.credential());
        String credentialId = parsedCredential.getId().getBase64Url();
        Device device = deviceRepository.findByWebauthnCredentialId(credentialId)
                .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_005));
        validateDeviceBeforeAssertion(device, challenge);

        AssertionResult result;
        try {
            result = relyingParty.finishAssertion(FinishAssertionOptions.builder()
                    .request(assertionRequest)
                    .response(PublicKeyCredential.parseAssertionResponseJson(writeJson(req.credential())))
                    .build());
        } catch (AssertionFailedException e) {
            recordFailedAssertion(device);
            throw new DomainException(ErrorCode.AUTH_027, "WebAuthn signature invalid", e);
        } catch (Exception e) {
            recordFailedAssertion(device);
            throw new DomainException(ErrorCode.AUTH_027, "WebAuthn assertion response invalid", e);
        }

        if (!result.isSuccess()) {
            recordFailedAssertion(device);
            throw new DomainException(ErrorCode.AUTH_027);
        }
        if (!result.isSignatureCounterValid()) {
            device.block(challenge.userId(), OffsetDateTime.now());
            throw new DomainException(ErrorCode.AUTH_028);
        }

        device.bumpSignatureCount(Math.toIntExact(result.getSignatureCount()));
        device.clearFailedAttempts();

        User user = userRepository.findById(challenge.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
        List<Long> groupIds = userGroupRepository.findAllByUserId(user.getUserId()).stream()
                .map(UserGroup::getGroupId)
                .sorted()
                .toList();
        Map<Long, String> groupNames = groupIds.isEmpty()
                ? Map.of()
                : groupRepository.findAllById(groupIds).stream()
                        .collect(Collectors.toMap(Group::getGroupId, Group::getName));
        List<LoginResponse.GroupSummary> groups = groupIds.stream()
                .sorted(Comparator.naturalOrder())
                .map(id -> new LoginResponse.GroupSummary(id.toString(), groupNames.getOrDefault(id, "")))
                .toList();

        JwtTokenProvider.IssuedToken token = jwtTokenProvider.issueAccessToken(
                new JwtTokenProvider.JwtClaimsInput(
                        user.getUserId(),
                        challenge.siteId(),
                        challenge.siteCode(),
                        user.getAuthority().name(),
                        user.getEmployeeNumber(),
                        user.getName(),
                        credentialId,
                        device.getDeviceType().name(),
                        groupIds));

        // 단일 세션 — 후입선출. 현재 토큰 jti 를 이번 발급분으로 교체(이전 토큰 즉시 무효),
        // 기존 refresh 세션 전부 revoke, 활성 WS kick.
        OffsetDateTime now = OffsetDateTime.now();
        int revokedRows = loginSessionRepository.revokeAllByUserId(user.getUserId(), now, "NEW_SESSION_TAKEOVER");
        accessTokenDenylist.setCurrentToken(
                user.getUserId(), token.jti(), jwtTokenProvider.refreshTokenExpiresInSeconds());
        sessionKicker.kick(user.getUserId(), "NEW_SESSION_TAKEOVER");
        log.info("TAKEOVER userId={} revokedSessions={} newJti={}",
                user.getUserId(), revokedRows, token.jti());

        String refreshToken = randomToken();
        loginSessionRepository.save(LoginSession.builder()
                .clientSessionId(UuidGenerator.v7())
                .userId(user.getUserId())
                .deviceId(device.getDeviceId())
                .sessionTokenHash(sha256(refreshToken))
                .userAgent(blankToDefault(servletRequest.getHeader("User-Agent"), "unknown"))
                .expiresAt(OffsetDateTime.now().plusSeconds(jwtTokenProvider.refreshTokenExpiresInSeconds()))
                .build());

        LoginResponse response = new LoginResponse(
                user.getUserId().toString(),
                challenge.siteId().toString(),
                challenge.siteCode(),
                challenge.siteName(),
                user.getAuthority().name(),
                groups,
                user.getName(),
                false,
                null,
                token.token(),
                jwtTokenProvider.accessTokenExpiresInSeconds(),
                clientDevice(device));

        // TODO: user_log INSERT (log_type='DEVICE', title='WEBAUTHN_LOGIN', severity='INFO')
        return new AuthenticationResult(response, refreshToken);
    }

    private Device upsertPendingDevice(WebAuthnRegistrationVerifyRequest req,
                                       WebAuthnChallengeStore.RegistrationChallenge challenge,
                                       AuthPrincipal me,
                                       RegistrationResult result,
                                       String credentialId) {
        String publicKey = result.getPublicKeyCose().getBase64Url();
        int signatureCount = Math.toIntExact(result.getSignatureCount());
        return deviceRepository.findByInstallId(req.installId())
                .map(existing -> {
                    if (!existing.getSiteId().equals(me.siteId())) {
                        throw new DomainException(ErrorCode.AUTH_025);
                    }
                    existing.refreshPendingRegistration(
                            req.deviceName(),
                            req.deviceType(),
                            me.userId(),
                            credentialId,
                            publicKey,
                            signatureCount);
                    applyBootstrapApprovalIfEligible(existing, me);
                    return existing;
                })
                .orElseGet(() -> {
                    Device device = Device.builder()
                            .deviceId(challenge.deviceId())
                            .siteId(me.siteId())
                            .installId(req.installId())
                            .deviceName(req.deviceName())
                            .deviceType(req.deviceType())
                            .registeredBy(me.userId())
                            .build();
                    device.attachCredential(credentialId, publicKey, signatureCount);
                    Device saved = deviceRepository.save(device);
                    applyBootstrapApprovalIfEligible(saved, me);
                    return saved;
                });
    }

    void applyBootstrapApprovalIfEligible(Device device, AuthPrincipal me) {
        if (!me.isAdmin()) {
            return;
        }
        if (deviceRepository.countBySiteIdAndStatus(me.siteId(), DeviceStatus.APPROVED) > 0) {
            return;
        }
        OffsetDateTime now = OffsetDateTime.now();
        device.approve(me.userId(), now);
        // TODO: user_log INSERT (log_type='DEVICE', title='AUTO_APPROVE_BOOTSTRAP', severity='WARN')
        log.warn("BOOTSTRAP auto-approve device={} site={} by={}",
                device.getDeviceId(), device.getSiteId(), me.userId());
    }

    private void validateDeviceBeforeAssertion(Device device, WebAuthnChallengeStore.AuthenticationChallenge challenge) {
        if (!device.getSiteId().equals(challenge.siteId()) || device.getStatus() != DeviceStatus.APPROVED) {
            throw new DomainException(ErrorCode.CLIENT_005);
        }
        escalateLockoutIfNeeded(device);
    }

    private void escalateLockoutIfNeeded(Device device) {
        OffsetDateTime now = OffsetDateTime.now();
        if (device.getFirstFailedAttemptAt() != null
                && device.getFailedAttemptCount() >= 30
                && device.getFirstFailedAttemptAt().plusHours(24).isAfter(now)) {
            throw new DomainException(ErrorCode.AUTH_030);
        }
        if (device.getFirstFailedAttemptAt() != null
                && device.getFailedAttemptCount() >= 5
                && device.getFirstFailedAttemptAt().plusMinutes(5).isAfter(now)) {
            throw new DomainException(ErrorCode.AUTH_029);
        }
    }

    private void recordFailedAssertion(Device device) {
        device.recordFailedAttempt(OffsetDateTime.now());
        escalateLockoutIfNeeded(device);
    }

    private ClientDeviceResponse clientDevice(Device device) {
        return new ClientDeviceResponse(
                device.getDeviceId().toString(),
                device.getSiteId().toString(),
                device.getStatus().name(),
                device.getDeviceType().name(),
                device.getDeviceName(),
                null,
                null,
                null,
                mask(device.getInstallId()),
                mask(device.getWebauthnCredentialId()),
                null,
                null,
                device.getApprovedAt(),
                null,
                device.getBlockedAt(),
                device.getSignatureCount(),
                device.getFailedAttemptCount(),
                device.getFirstFailedAttemptAt(),
                OffsetDateTime.now(),
                device.getCreatedAt(),
                device.getUpdatedAt());
    }

    private String writeOptions(PublicKeyCredentialCreationOptions options) {
        try {
            return options.toJson();
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to serialize WebAuthn options", e);
        }
    }

    private PublicKeyCredentialCreationOptions readRegistrationOptions(String json) {
        try {
            return PublicKeyCredentialCreationOptions.fromJson(json);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.AUTH_023, "Invalid registration challenge", e);
        }
    }

    private String writeAssertionRequest(AssertionRequest request) {
        try {
            return request.toJson();
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to serialize assertion request", e);
        }
    }

    private AssertionRequest readAssertionRequest(String json) {
        try {
            return AssertionRequest.fromJson(json);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.AUTH_023, "Invalid authentication challenge", e);
        }
    }

    private JsonNode browserPublicKey(PublicKeyCredentialCreationOptions options) {
        try {
            return readBrowserJson(options.toCredentialsCreateJson()).get("publicKey");
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to serialize browser options", e);
        }
    }

    private JsonNode browserPublicKey(AssertionRequest request) {
        try {
            return readBrowserJson(request.toCredentialsGetJson()).get("publicKey");
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to serialize browser options", e);
        }
    }

    private JsonNode readBrowserJson(String json) {
        try {
            return objectMapper.readTree(json);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to parse WebAuthn browser JSON", e);
        }
    }

    private String writeJson(JsonNode node) {
        try {
            return objectMapper.writeValueAsString(node);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_003, "Invalid WebAuthn payload", e);
        }
    }

    private PublicKeyCredential<?, ?> parseAssertionCredential(JsonNode node) {
        try {
            return PublicKeyCredential.parseAssertionResponseJson(writeJson(node));
        } catch (Exception e) {
            throw new DomainException(ErrorCode.AUTH_027, "Invalid WebAuthn assertion payload", e);
        }
    }

    private String randomToken() {
        byte[] bytes = new byte[32];
        SECURE_RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    private String sha256(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(digest.digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to hash refresh token", e);
        }
    }

    private String blankToDefault(String value, String fallback) {
        return value == null || value.isBlank() ? fallback : value;
    }

    private String mask(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        return value.length() <= 8 ? value : value.substring(0, 8);
    }

    public record AuthenticationResult(LoginResponse loginResponse, String refreshToken) {}
}
