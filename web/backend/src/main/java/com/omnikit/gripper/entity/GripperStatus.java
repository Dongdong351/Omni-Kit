package com.omnikit.gripper.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 그리퍼 현재 상태 1:1 (SQL {@code gripper_status}).
 *
 * <p>{@link #connectionStatus} 단일 컬럼이 그리퍼 연결 여부를 표현 (정책 변경 14 — {@code gripper.status} 컬럼은 제거됨).
 */
@Entity
@Table(name = "gripper_status")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class GripperStatus {

    @Id
    @Column(name = "gripper_id")
    private Long gripperId;

    @Column(name = "connection_status", nullable = false)
    private boolean connectionStatus;

    @Column(name = "updated_by", columnDefinition = "uuid")
    private UUID updatedBy;

    @Column(name = "updated_at", nullable = false)
    private OffsetDateTime updatedAt;
}
