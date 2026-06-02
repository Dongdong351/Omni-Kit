package com.omnikit.gripper.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 로봇-그리퍼 부착/탈착 이벤트 로그 (SQL {@code robot_gripper_assignment}, omni-kit.sql §4 도메인 4).
 *
 * <p>{@code work_type=true} = 부착, {@code false} = 탈착 이벤트. 시계열 append-only.
 *
 * <p>{@link com.omnikit.robot.entity.RobotStatus#robotGripperAssignmentId} 는 현재 부착된 그리퍼 식별
 * (가장 최근 {@code work_type=true} assignment). 탈착 후에도 assignment_id 는 NULL 처리될 수 있고,
 * 본 EP(ROBOT-002/003)는 assignment 의 {@code work_type} 으로 부착 여부 재확인한다.
 */
@Entity
@Table(name = "robot_gripper_assignment")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RobotGripperAssignment {

    @Id
    @Column(name = "robot_gripper_assignment_id")
    private Long robotGripperAssignmentId;

    @Column(name = "robot_id", nullable = false)
    private Long robotId;

    @Column(name = "gripper_id", nullable = false)
    private Long gripperId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "work_type", nullable = false)
    private boolean workType;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public boolean isAttached() {
        return this.workType;
    }

    /** GRIPPER-007 / GRIPPER-008 부착·탈착 이벤트 생성 팩토리. */
    public static RobotGripperAssignment newEvent(long assignmentId, long robotId, long gripperId,
                                                  UUID userId, boolean workType) {
        RobotGripperAssignment a = new RobotGripperAssignment();
        a.robotGripperAssignmentId = assignmentId;
        a.robotId = robotId;
        a.gripperId = gripperId;
        a.userId = userId;
        a.workType = workType;
        a.createdAt = OffsetDateTime.now();
        return a;
    }
}
