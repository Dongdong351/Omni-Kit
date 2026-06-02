package com.omnikit.auth.webauthn;

import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.repository.DeviceRepository;
import com.yubico.webauthn.CredentialRepository;
import com.yubico.webauthn.RegisteredCredential;
import com.yubico.webauthn.data.ByteArray;
import com.yubico.webauthn.data.PublicKeyCredentialDescriptor;
import com.yubico.webauthn.data.PublicKeyCredentialType;
import java.nio.ByteBuffer;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
public class DeviceCredentialRepository implements CredentialRepository {

    private static final String SITE_USERNAME_PREFIX = "site:";

    private final DeviceRepository deviceRepository;

    @Override
    public Set<PublicKeyCredentialDescriptor> getCredentialIdsForUsername(String username) {
        Long siteId = parseSiteUsername(username);
        if (siteId == null) {
            return Set.of();
        }
        return deviceRepository
                .findAllBySiteIdAndStatusAndWebauthnCredentialIdIsNotNullOrderByCreatedAtDesc(
                        siteId, DeviceStatus.APPROVED)
                .stream()
                .map(device -> PublicKeyCredentialDescriptor.builder()
                        .id(byteArray(device.getWebauthnCredentialId()))
                        .type(PublicKeyCredentialType.PUBLIC_KEY)
                        .build())
                .collect(Collectors.toSet());
    }

    @Override
    public Optional<ByteArray> getUserHandleForUsername(String username) {
        return Optional.empty();
    }

    @Override
    public Optional<String> getUsernameForUserHandle(ByteArray userHandle) {
        UUID deviceId = uuidFromBytes(userHandle.getBytes());
        return deviceRepository.findById(deviceId)
                .map(device -> SITE_USERNAME_PREFIX + device.getSiteId());
    }

    @Override
    public Optional<RegisteredCredential> lookup(ByteArray credentialId, ByteArray userHandle) {
        UUID deviceId = uuidFromBytes(userHandle.getBytes());
        return deviceRepository.findById(deviceId)
                .filter(device -> credentialId.getBase64Url().equals(device.getWebauthnCredentialId()))
                .map(this::registeredCredential);
    }

    @Override
    public Set<RegisteredCredential> lookupAll(ByteArray credentialId) {
        return deviceRepository.findByWebauthnCredentialId(credentialId.getBase64Url())
                .map(this::registeredCredential)
                .map(Set::of)
                .orElseGet(Set::of);
    }

    private RegisteredCredential registeredCredential(Device device) {
        return RegisteredCredential.builder()
                .credentialId(byteArray(device.getWebauthnCredentialId()))
                .userHandle(bytesFromUuid(device.getDeviceId()))
                .publicKeyCose(byteArray(device.getWebauthnPublicKey()))
                .signatureCount(device.getSignatureCount())
                .build();
    }

    private ByteArray byteArray(String base64Url) {
        try {
            return ByteArray.fromBase64Url(base64Url);
        } catch (Exception e) {
            throw new IllegalStateException("Invalid stored WebAuthn base64url value", e);
        }
    }

    private Long parseSiteUsername(String username) {
        if (username == null || !username.startsWith(SITE_USERNAME_PREFIX)) {
            return null;
        }
        try {
            return Long.parseLong(username.substring(SITE_USERNAME_PREFIX.length()));
        } catch (NumberFormatException e) {
            return null;
        }
    }

    public static ByteArray bytesFromUuid(UUID value) {
        ByteBuffer buffer = ByteBuffer.allocate(16);
        buffer.putLong(value.getMostSignificantBits());
        buffer.putLong(value.getLeastSignificantBits());
        return new ByteArray(buffer.array());
    }

    public static UUID uuidFromBytes(byte[] value) {
        if (value.length != 16) {
            throw new IllegalArgumentException("UUID userHandle must be 16 bytes");
        }
        ByteBuffer buffer = ByteBuffer.wrap(value);
        return new UUID(buffer.getLong(), buffer.getLong());
    }
}
