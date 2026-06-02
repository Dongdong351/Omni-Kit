package com.omnikit.robot.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 현재 로봇 상태 1:1 (SQL {@code robot_status}).
 *
 * <p>Free Drive 4컬럼(정책 RG-5)와 CHECK 제약(`ck_robot_free_drive_consistency`)이 일관성을 강제한다.
 * 부착된 그리퍼는 {@code robot_gripper_assignment_id} (NULL이면 미부착).
 */
@Entity
@Table(name = "robot_status")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RobotStatus {

    @Id
    @Column(name = "robot_id")
    private Long robotId;

    @Column(name = "robot_gripper_assignment_id")
    private Long robotGripperAssignmentId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "connection_status", nullable = false)
    private boolean connectionStatus;

    @Enumerated(EnumType.STRING)
    @Column(name = "operation_status", nullable = false, length = 20)
    private OperationStatus operationStatus;

    @Column(name = "free_drive_active", nullable = false)
    private boolean freeDriveActive;

    @Column(name = "free_drive_started_at")
    private OffsetDateTime freeDriveStartedAt;

    @Column(name = "free_drive_started_by", columnDefinition = "uuid")
    private UUID freeDriveStartedBy;

    @Column(name = "free_drive_expires_at")
    private OffsetDateTime freeDriveExpiresAt;

    @Column(name = "updated_at", nullable = false)
    private OffsetDateTime updatedAt;

    /** evt/status: MQTT 상태 스트림 동기화. 수신 자체가 연결 확인이므로 connectionStatus = true. */
    public void syncFromMqttStatus(OperationStatus opStatus, boolean freeDriveActive, OffsetDateTime now) {
        this.connectionStatus = true;
        // MAINTENANCE 는 백엔드 제어 상태(로봇 motionState 에 대응값 없음) — maintenance/exit
        // API 로만 해제. 그 전까지 ~30Hz evt/status 가 operationStatus 를 IDLE 로 덮어쓰지 못하게 보존.
        if (this.operationStatus != OperationStatus.MAINTENANCE) {
            this.operationStatus = opStatus;
        }
        // freeDriveActive 는 의도적으로 여기서 반영하지 않는다.
        // free-drive 는 ROBOT-016 enable/disable API + 만료 워커 + evt/freedrive(syncFreeDrive)
        // 만 권위 채널이며, started_at/started_by 동반 컬럼을 항상 함께 갱신한다.
        // ~30Hz evt/status 가 동반 컬럼 없이 freeDriveActive 만 true 로 덮어쓰면
        // ck_robot_free_drive_consistency (active=true ↔ started_at·started_by NOT NULL)
        // 위반(SQLState 23514)으로 트랜잭션이 롤백되어 상태 동기화가 통째로 실패한다.
        this.updatedAt = now;
    }

    /** evt/freedrive: FreeDrive 컬럼 동기화. active=false 시 관련 컬럼 전체 초기화. */
    public void syncFreeDrive(boolean active, OffsetDateTime expiresAt, OffsetDateTime now) {
        this.freeDriveActive = active;
        if (!active) {
            this.freeDriveStartedAt = null;
            this.freeDriveStartedBy = null;
            this.freeDriveExpiresAt = null;
        } else {
            this.freeDriveExpiresAt = expiresAt;
        }
        this.updatedAt = now;
    }

    /** evt/event DISCONNECTED: 연결 해제 처리. */
    public void markDisconnected(OffsetDateTime now) {
        this.connectionStatus = false;
        this.updatedAt = now;
    }
}
