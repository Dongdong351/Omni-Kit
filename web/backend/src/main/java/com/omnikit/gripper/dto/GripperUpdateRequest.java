package com.omnikit.gripper.dto;

/**
 * GRIPPER-004 요청 (PATCH-like). {@code gripperModelId}/{@code siteId} 불변, {@code connectionStatus}
 * 는 시스템 자동 갱신이라 본 API 에서 변경 불가.
 */
public record GripperUpdateRequest(
        String serialNumber,
        String firmwareVersion,
        String isExternalGrip,
        String isFingerInward) {
}
