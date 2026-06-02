package com.omnikit.device.entity;

/** device.status values. */
public enum DeviceStatus {
    PENDING,
    APPROVED,
    BLOCKED,
    REVOKED,
    /** 폐기(REVOKED) 후 사용자가 재승인을 요청한 상태. admin 이 approve 호출하면 APPROVED 로 복귀. */
    REVOKED_PENDING_REAPPROVAL
}
