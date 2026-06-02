package com.omnikit.mqtt;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** evt/* 토픽별 payload 레코드 모음. {@code @JsonIgnoreProperties} 로 미지 필드 무시. */
public final class MqttEvtPayloads {

    private MqttEvtPayloads() {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record StatusPayload(
            String robotStatus,
            boolean freeDriveActive,
            String motionState,
            JointAngles currentJointAngles,
            // evt/status 의 TCP pose (mm / deg, base_link 기준). 로봇 미발행 시 null.
            Double currentPosX, Double currentPosY, Double currentPosZ,
            Double currentRotX, Double currentRotY, Double currentRotZ) {}

    /** evt/status 의 currentJointAngles — 6축 각도(로봇이 deg 로 발행, 프론트가 deg/rad 자동 판별). */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record JointAngles(
            Double j1, Double j2, Double j3, Double j4, Double j5, Double j6) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record FreeDrivePayload(
            boolean active,
            String reason,
            Double remainingSeconds) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record SafetyPayload(
            String safetyMode,
            Integer modeId,
            String previousMode) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record EventPayload(
            String eventType,
            String result,
            String message,
            String errorCode,
            String trigger,
            String actionType,
            Boolean objectDetected,
            Long recipeId,
            Integer stepsExecuted,
            // STEP_STARTED/STEP_COMPLETED/STEP_FAILED 시 브릿지가 echo 하는 cmd 의 stepOrder.
            // 실 로봇 연속 jog(RealRobotJogService) single-flight 상관(correlation)에 사용.
            Integer stepOrder) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record HeartbeatPayload(
            String robotId,
            Double uptimeSec) {}

    /**
     * evt/conversation — LLM↔사용자 대화 (live-only, DB 미저장).
     *
     * <p>role: {@code "user"}(STT 발화) | {@code "assistant"}(LLM text block).
     * 같은 {@code turnId} 로 묶어 user 1 + assistant N (append) 으로 표시(프론트 책임).
     */
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record ConversationPayload(
            String role,
            String content,
            Integer turnId) {}
}
