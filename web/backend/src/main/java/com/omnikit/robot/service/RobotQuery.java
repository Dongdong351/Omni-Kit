package com.omnikit.robot.service;

import com.omnikit.robot.entity.OperationStatus;

/**
 * ROBOT-001 쿼리 파라미터 묶음 (NULL 가능).
 */
public record RobotQuery(
        OperationStatus operationStatus,
        Boolean connectionStatus,
        Long groupId,
        String keyword,
        boolean includeDeleted) {
}
