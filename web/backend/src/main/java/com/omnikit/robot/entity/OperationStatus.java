package com.omnikit.robot.entity;

/**
 * {@code robot_status.operation_status} CHECK enum.
 *
 * <p>{@code MAINTENANCE}는 ROBOT-018/019 진입·종료로 들어가는 정비 모드. DRAFT recipe 시범 실행·
 * 그리퍼 부착/탈착 가드의 사전 조건 (정책 1-a / 정책 변경 14).
 *
 * <p>{@code FAULT}는 admin 이 "고장"으로 명시 마킹한 상태. 대시보드는 오류(red) 카테고리로 분류한다.
 * DRAFT 실행·작업 실행 모두 불가. MAINTENANCE 와 의미가 다르므로 별도 enum.
 */
public enum OperationStatus {
    IDLE,
    RUNNING,
    PAUSED,
    STOPPED,
    ERROR,
    MAINTENANCE,
    FAULT
}
