package com.omnikit.mqtt;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/** cmd/* 토픽별 payload 레코드 모음. null 필드는 직렬화에서 제외. */
public final class MqttCmdPayloads {

    private MqttCmdPayloads() {}

    /** cmd/move — 단일 이동 또는 HOME 복귀. */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record MovePayload(
            String actionType,
            String motionType,
            Double posX, Double posY, Double posZ,
            Double rotX, Double rotY, Double rotZ,
            String homeName,
            Double speed,
            Double acceleration,
            Boolean dryRun) {}

    /** cmd/stop — 즉시 정지. graceful=true: 감속 후 정지, false: 즉시 모터 락. */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record StopPayload(
            String reason,
            boolean graceful) {}

    /** cmd/recover — E-Stop / Protective-Stop 복구. */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record RecoverPayload(
            String reason) {}

    /** cmd/gripper — 그리퍼 폭·힘 제어. speed 는 MQTT 페이로드에 미포함 (spec §3.3). */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record GripperPayload(
            double width,
            double force) {}

    /** cmd/freedrive — Free Drive 토글. */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record FreeDrivePayload(
            boolean enabled,
            Double timeoutSeconds) {}

    /**
     * cmd/run_program — RECIPE-006 pick-place 시퀀스 (1차 MVP: PICK×1 + PLACE×1).
     *
     * <p>jobId/jobName 은 topic_reference.md §4.7 SSOT 필드명. jobId = 실행 id(robotRecipeId)
     * 문자열 — envelope correlationId 와 동일 값이라 로봇이 JOB_* 에 echo 한 jobId 가
     * recipe_log execution 과 정합한다 (recipe 템플릿 id 아님).
     */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record RunProgramPayload(
            String jobId,
            String jobName,
            PosPayload source,
            PosPayload target,
            String homeName,
            Double approachOffsetZ,
            Double speed,
            Double acceleration,
            Double gripWidth,
            Double releaseWidth,
            Double gripForce,
            Integer repeatCount) {}

    /** 3D 위치+자세 — posX/Y/Z: mm, rotX/Y/Z: deg (base_link 기준 TCP RPY). */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record PosPayload(
            Double posX, Double posY, Double posZ,
            Double rotX, Double rotY, Double rotZ) {}

    /**
     * cmd/move_tcp — 실시간 제어 페이지 TCP jog (SSOT topic_reference §4.1).
     * 전체 TCP pose 절대값을 매 tick 전송. speed/acceleration 은 0~1 scaling.
     */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record MoveTcpPayload(
            Integer stepOrder,
            String actionType,
            String motionType,
            Double posX, Double posY, Double posZ,
            Double rotX, Double rotY, Double rotZ,
            String homeName,
            Double speed,
            Double acceleration,
            Boolean dryRun) {}

    /**
     * cmd/move_joint — 실시간 제어 페이지 Joint jog (SSOT topic_reference §4.2).
     * jointAngles: deg array[6] (SSOT 는 list/dict 모두 허용 — list 전송).
     */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record MoveJointPayload(
            Integer stepOrder,
            List<Double> jointAngles,
            Double speed,
            Double acceleration,
            Boolean dryRun) {}
}
