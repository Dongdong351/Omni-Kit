package com.omnikit.device.repository;

import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.entity.DeviceType;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface DeviceRepository extends JpaRepository<Device, UUID> {

    Optional<Device> findByWebauthnCredentialId(String credentialId);

    Optional<Device> findByInstallId(String installId);

    List<Device> findAllBySiteIdOrderByCreatedAtDesc(Long siteId);

    List<Device> findAllBySiteIdAndStatusOrderByCreatedAtDesc(Long siteId, DeviceStatus status);

    List<Device> findAllBySiteIdAndStatusAndWebauthnCredentialIdIsNotNullOrderByCreatedAtDesc(
            Long siteId, DeviceStatus status);

    List<Device> findAllBySiteIdAndDeviceTypeOrderByCreatedAtDesc(Long siteId, DeviceType deviceType);

    List<Device> findAllBySiteIdAndStatusAndDeviceTypeOrderByCreatedAtDesc(
            Long siteId, DeviceStatus status, DeviceType deviceType);

    long countBySiteIdAndStatus(Long siteId, DeviceStatus status);

    Optional<Device> findFirstByRegisteredByAndSiteIdOrderByCreatedAtDesc(UUID registeredBy, Long siteId);
}
