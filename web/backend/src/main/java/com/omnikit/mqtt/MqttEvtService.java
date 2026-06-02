package com.omnikit.mqtt;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.mqtt.MqttEvtPayloads.ConversationPayload;
import com.omnikit.mqtt.MqttEvtPayloads.EventPayload;
import com.omnikit.mqtt.MqttEvtPayloads.FreeDrivePayload;
import com.omnikit.mqtt.MqttEvtPayloads.HeartbeatPayload;
import com.omnikit.mqtt.MqttEvtPayloads.JointAngles;
import com.omnikit.mqtt.MqttEvtPayloads.StatusPayload;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.omnikit.robot.service.RealRobotJogService;
import com.omnikit.websocket.WsBroadcaster;
import jakarta.persistence.EntityManager;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

/**
 * MQTT evt/* 핸들러. MqttEvtRouter 에서 토픽별로 위임받는다.
 *
 * <p>evt/status: 10Hz 스트림 — DB 갱신만, WS broadcast 없음 (과부하 방지).
 * evt/freedrive: DB 갱신 + WS broadcast (저빈도).
 * evt/event: JOB_STARTED/JOB_COMPLETED/JOB_FAILED → recipe_log INSERT + robot_status UPDATE + WS.
 * evt/safety: 로그만 (robot_status 에 safetyMode 컬럼 없음).
 * system/heartbeat: 인메모리 lastSeen 추적.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class MqttEvtService {

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RecipeLogRepository recipeLogRepository;
    private final RobotRecipeRepository robotRecipeRepository;
    private final WsBroadcaster wsBroadcaster;
    private final ObjectMapper objectMapper;
    private final EntityManager entityManager;
    // 빈 순환 차단: RealRobotJogService → MqttEvtService(시드) 와 역방향(완료 통지)이
    // 순환. ObjectProvider 는 생성 시점에 RealRobotJogService 를 해석하지 않아 순환 없음.
    private final ObjectProvider<RealRobotJogService> realRobotJogServiceProvider;

    /** heartbeat lastSeen: robotMqttId(e.g."ur5_main") → Instant */
    private final ConcurrentHashMap<String, Instant> lastHeartbeat = new ConcurrentHashMap<>();

    /** robotId → 직전 evt/status 6축 관절(deg) 스냅샷 — 실 로봇 연속 jog 시드용. */
    private final ConcurrentHashMap<Long, double[]> lastJoints = new ConcurrentHashMap<>();

    /** 실 로봇 연속 jog START 시 출발 자세. 스냅샷 미수신이면 empty(START 무시). */
    public Optional<double[]> getLastJoints(long robotId) {
        double[] j = lastJoints.get(robotId);
        return j == null ? Optional.empty() : Optional.of(j.clone());
    }

    // 종료 evt(JOB_/STEP_ COMPLETED·FAILED) QoS1 at-least-once 중복 수신 dedup.
    // 인바운드 어댑터엔 messageId dedup 이 없어, 재전송 시 recipe_log 중복 INSERT +
    // status 재flip 발생 → evt messageId LRU(최근 N) 로 1회만 종료 처리.
    private static final int TERMINAL_DEDUP_MAX = 2048;
    private final Map<String, Boolean> processedTerminalEvt = Collections.synchronizedMap(
            new LinkedHashMap<>(512, 0.75f, false) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<String, Boolean> eldest) {
                    return size() > TERMINAL_DEDUP_MAX;
                }
            });

    /** 종료 evt 최초 수신이면 true, QoS1 중복 재전송이면 false. messageId 없으면 dedup 불가 → true. */
    private boolean firstTerminalDelivery(String evtMessageId) {
        if (evtMessageId == null) return true;
        return processedTerminalEvt.putIfAbsent(evtMessageId, Boolean.TRUE) == null;
    }

    // evt/status 는 ~38Hz 고빈도 — DB 동기화는 매 tick 유지하되 WS broadcast 만
    // 10Hz(100ms) 로 coalesce 하여 WS 폭주 방지.
    private static final long STATUS_BROADCAST_MIN_INTERVAL_MS = 100L;
    /** robotId → 마지막 WS status broadcast 시각 (스로틀) */
    private final ConcurrentHashMap<Long, Instant> lastStatusBroadcast = new ConcurrentHashMap<>();

    @Transactional
    public void handleStatus(String mqttTopicBase, String json, boolean retained) {
        try {
            MqttEnvelope<StatusPayload> env = objectMapper.readValue(json, new TypeReference<>() {});
            StatusPayload p = env.payload();
            if (p == null) return;

            findStatus(mqttTopicBase).ifPresent(status -> {
                OperationStatus opStatus = motionToOperationStatus(p.motionState());
                status.syncFromMqttStatus(opStatus, p.freeDriveActive(), OffsetDateTime.now(ZoneOffset.UTC));
                log.debug("evt/status synced — {} opStatus={} freeDrive={}", mqttTopicBase, opStatus, p.freeDriveActive());
                // WS 실시간 반영 — DB 는 매 tick 동기화, WS push 만 100ms coalesce (10Hz).
                long robotId = status.getRobotId();
                // 실 로봇 연속 jog 시드 스냅샷 — 매 tick 갱신(저빈도 coalesce 무관).
                JointAngles ja = p.currentJointAngles();
                if (ja != null && ja.j1() != null && ja.j2() != null && ja.j3() != null
                        && ja.j4() != null && ja.j5() != null && ja.j6() != null) {
                    lastJoints.put(robotId, new double[]{
                            ja.j1(), ja.j2(), ja.j3(), ja.j4(), ja.j5(), ja.j6()});
                }
                Instant now = Instant.now();
                Instant prev = lastStatusBroadcast.get(robotId);
                if (prev == null
                        || now.toEpochMilli() - prev.toEpochMilli() >= STATUS_BROADCAST_MIN_INTERVAL_MS) {
                    lastStatusBroadcast.put(robotId, now);
                    wsBroadcaster.broadcastRobotStatus(robotId, toJointList(p.currentJointAngles()), toTcpList(p));
                }
            });
        } catch (Exception e) {
            log.warn("evt/status parse/update error [{}]: {}", mqttTopicBase, e.getMessage());
        }
    }

    @Transactional
    public void handleFreeDrive(String mqttTopicBase, String json, boolean retained) {
        try {
            MqttEnvelope<FreeDrivePayload> env = objectMapper.readValue(json, new TypeReference<>() {});
            FreeDrivePayload p = env.payload();
            if (p == null) return;

            findRobot(mqttTopicBase).ifPresent(robot ->
                    robotStatusRepository.findById(robot.getRobotId()).ifPresent(status -> {
                        OffsetDateTime expiresAt = p.active() && p.remainingSeconds() != null
                                ? OffsetDateTime.now(ZoneOffset.UTC).plusSeconds(p.remainingSeconds().longValue())
                                : null;
                        status.syncFreeDrive(p.active(), expiresAt, OffsetDateTime.now(ZoneOffset.UTC));
                        log.info("evt/freedrive synced — {} active={} reason={}", mqttTopicBase, p.active(), p.reason());
                        wsBroadcaster.broadcastRobotStatus(robot.getRobotId());
                    }));
        } catch (Exception e) {
            log.warn("evt/freedrive parse/update error [{}]: {}", mqttTopicBase, e.getMessage());
        }
    }

    @Transactional
    public void handleEvent(String mqttTopicBase, String json, boolean retained) {
        if (retained) {
            log.debug("evt/event retained snapshot skipped — {}", mqttTopicBase);
            return;
        }
        try {
            MqttEnvelope<EventPayload> env = objectMapper.readValue(json, new TypeReference<>() {});
            EventPayload p = env.payload();
            if (p == null) return;

            log.info("evt/event — robot={} eventType={} result={} correlationId={}",
                    mqttTopicBase, p.eventType(), p.result(), env.correlationId());

            if ("DISCONNECTED".equals(p.eventType())) {
                findStatus(mqttTopicBase).ifPresent(s -> s.markDisconnected(OffsetDateTime.now(ZoneOffset.UTC)));
            } else if ("RECONNECTED".equals(p.eventType())) {
                findStatus(mqttTopicBase).ifPresent(s -> {
                    s.syncFromMqttStatus(OperationStatus.IDLE, false, OffsetDateTime.now(ZoneOffset.UTC));
                    log.info("RECONNECTED — robot={}", mqttTopicBase);
                });
                findRobot(mqttTopicBase).ifPresent(r -> wsBroadcaster.broadcastRobotStatus(r.getRobotId()));
            } else if ("STOP_TRIGGERED".equals(p.eventType())) {
                findStatus(mqttTopicBase).ifPresent(s ->
                        s.syncFromMqttStatus(OperationStatus.IDLE, s.isFreeDriveActive(), OffsetDateTime.now(ZoneOffset.UTC)));
                findRobot(mqttTopicBase).ifPresent(r -> wsBroadcaster.broadcastRobotStatus(r.getRobotId()));
                log.info("STOP_TRIGGERED — robot={}", mqttTopicBase);
            } else if ("STEP_COMPLETED".equals(p.eventType())) {
                // 실 로봇 연속 jog single-flight 진행 — onMoveResult 가 correlationId+
                // stepOrder 로 인플라이트만 매칭, 비-jog STEP_* 은 무간섭(조기 반환).
                findRobot(mqttTopicBase).ifPresent(r ->
                        realRobotJogServiceProvider.getObject().onMoveResult(
                                r.getRobotId(), env.correlationId(), p.stepOrder(), true));
                // move 레시피(cmd/move) 실행 종료 — correlationId=robotRecipeId 인 경우만 닫음.
                handleMoveExecutionResult(env.correlationId(), env.messageId(), true, p, mqttTopicBase);
            } else if ("STEP_FAILED".equals(p.eventType())) {
                // 옵션1 — step 실패 사유 가시화. 상위 log.info 는 message/errorCode 미출력이라
                // 별도 WARN 으로 사유(errorCode/message) 노출 (브릿지 측 실패 추적용).
                log.warn("STEP_FAILED — robot={} actionType={} result={} errorCode={} message={} correlationId={}",
                        mqttTopicBase, p.actionType(), p.result(), p.errorCode(), p.message(), env.correlationId());
                findRobot(mqttTopicBase).ifPresent(r ->
                        realRobotJogServiceProvider.getObject().onMoveResult(
                                r.getRobotId(), env.correlationId(), p.stepOrder(), false));
                handleMoveExecutionResult(env.correlationId(), env.messageId(), false, p, mqttTopicBase);
            } else if (p.eventType() != null && p.eventType().startsWith("JOB_")) {
                handleJobEvent(p, env.correlationId(), env.messageId(), mqttTopicBase);
            }
        } catch (Exception e) {
            log.warn("evt/event parse/update error [{}]: {}", mqttTopicBase, e.getMessage());
        }
    }

    public void handleSafety(String mqttTopicBase, String json, boolean retained) {
        log.info("evt/safety — robot={} retained={} payload={}", mqttTopicBase, retained, json);
    }

    /**
     * evt/conversation — LLM↔사용자 대화 패스스루. DB 미저장(live-only) → {@code @Transactional} 불필요.
     * envelope.timestamp 우선, null 이면 WsBroadcaster 가 수신 시각으로 폴백.
     * 같은 turnId 로 묶는 책임은 프론트(localStorage).
     */
    public void handleConversation(String mqttTopicBase, String json, boolean retained) {
        try {
            MqttEnvelope<ConversationPayload> env = objectMapper.readValue(json, new TypeReference<>() {});
            ConversationPayload p = env.payload();
            if (p == null) return;
            findRobot(mqttTopicBase).ifPresent(robot -> {
                wsBroadcaster.broadcastConversation(
                        robot.getRobotId(), p.role(), p.content(), p.turnId(), env.timestamp());
                log.debug("evt/conversation — {} role={} turnId={}", mqttTopicBase, p.role(), p.turnId());
            });
        } catch (Exception e) {
            log.warn("evt/conversation parse error [{}]: {}", mqttTopicBase, e.getMessage());
        }
    }

    public void handleHeartbeat(String json) {
        try {
            MqttEnvelope<HeartbeatPayload> env = objectMapper.readValue(json, new TypeReference<>() {});
            HeartbeatPayload p = env.payload();
            String key = (p != null && p.robotId() != null) ? p.robotId() : "unknown";
            lastHeartbeat.put(key, Instant.now());
            log.debug("heartbeat — robotId={} uptime={}s", key, p != null ? p.uptimeSec() : null);
        } catch (Exception e) {
            log.debug("heartbeat parse error: {}", e.getMessage());
        }
    }

    /** 30초 STALE 타임아웃 체크에 사용. */
    public Optional<Instant> getLastHeartbeat(String robotMqttId) {
        return Optional.ofNullable(lastHeartbeat.get(robotMqttId));
    }

    // ── JOB 이벤트 처리 ────────────────────────────────────────────────────

    /**
     * JOB_STARTED / JOB_COMPLETED / JOB_FAILED 처리.
     * correlationId = robotRecipeId (cmd/run_program 발행 시 설정).
     */
    private void handleJobEvent(EventPayload p, String correlationId, String evtMessageId,
                                String mqttTopicBase) {
        if (correlationId == null) {
            log.warn("evt/event {} missing correlationId — ignored", p.eventType());
            return;
        }
        long robotRecipeId;
        try {
            robotRecipeId = Long.parseLong(correlationId);
        } catch (NumberFormatException e) {
            log.warn("evt/event {} correlationId not a robotRecipeId: {} — ignored", p.eventType(), correlationId);
            return;
        }

        RobotRecipe rr = robotRecipeRepository.findById(robotRecipeId).orElse(null);
        if (rr == null) {
            log.warn("evt/event {} robotRecipeId={} not found — ignored", p.eventType(), robotRecipeId);
            return;
        }

        switch (p.eventType()) {
            case "JOB_STARTED" -> {
                recipeLogRepository.save(RecipeLog.create(
                        IdGenerator.nextId(), robotRecipeId, rr.getUserId(),
                        "STARTED", null, "INFO", "RUNNING"));
                wsBroadcaster.broadcastExecutionProgress(robotRecipeId, "STARTED",
                        "Job execution started on robot", null, null);
                log.info("JOB_STARTED — executionId={} robot={}", robotRecipeId, mqttTopicBase);
            }
            case "JOB_COMPLETED" -> {
                if (!firstTerminalDelivery(evtMessageId)) {
                    log.debug("duplicate JOB_COMPLETED msgId={} executionId={} — skip", evtMessageId, robotRecipeId);
                    return;
                }
                recordExecutionOutcome(robotRecipeId, rr, true, null, p.stepsExecuted(),
                        "Job completed successfully");
                log.info("JOB_COMPLETED — executionId={} robot={}", robotRecipeId, mqttTopicBase);
            }
            case "JOB_FAILED" -> {
                String detail = p.message() != null ? p.message()
                        : (p.errorCode() != null ? p.errorCode() : "");
                if (!firstTerminalDelivery(evtMessageId)) {
                    log.debug("duplicate JOB_FAILED msgId={} executionId={} — skip", evtMessageId, robotRecipeId);
                    return;
                }
                recordExecutionOutcome(robotRecipeId, rr, false, detail, null, null);
                log.info("JOB_FAILED — executionId={} robot={} reason={}", robotRecipeId, mqttTopicBase, detail);
            }
            default -> log.debug("evt/event unhandled JOB type={}", p.eventType());
        }
    }

    /**
     * 실행 종료 공통 처리 — recipe_log INSERT + robot_status 전이 + WS 진행률.
     * pick&place(JOB_COMPLETED/JOB_FAILED) 와 move 레시피(STEP_COMPLETED/STEP_FAILED) 공용.
     * 종료 evt 중복 dedup·로깅은 호출부 책임 — 여기서는 상태 전이만 수행한다.
     */
    private void recordExecutionOutcome(long robotRecipeId, RobotRecipe rr, boolean success,
                                        String detail, Integer stepsExecuted, String successProgressMessage) {
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        if (success) {
            String content = stepsExecuted != null ? "{\"stepsExecuted\":" + stepsExecuted + "}" : null;
            recipeLogRepository.save(RecipeLog.create(
                    IdGenerator.nextId(), robotRecipeId, rr.getUserId(),
                    "SUCCESS", content, "INFO", "SUCCESS"));
            entityManager.createNativeQuery(
                    "UPDATE robot_status SET operation_status = 'IDLE', updated_at = :now WHERE robot_id = :robotId")
                    .setParameter("now", now)
                    .setParameter("robotId", rr.getRobotId())
                    .executeUpdate();
            wsBroadcaster.broadcastRobotStatus(rr.getRobotId());
            wsBroadcaster.broadcastExecutionProgress(robotRecipeId, "SUCCESS",
                    successProgressMessage, null, null);
        } else {
            String safeDetail = detail == null ? "" : detail;
            String content = safeDetail.isEmpty() ? null : "{\"message\":\"" + safeDetail + "\"}";
            recipeLogRepository.save(RecipeLog.create(
                    IdGenerator.nextId(), robotRecipeId, rr.getUserId(),
                    "FAILED", content, "ERROR", "FAILED"));
            entityManager.createNativeQuery(
                    "UPDATE robot_status SET operation_status = 'ERROR', updated_at = :now WHERE robot_id = :robotId")
                    .setParameter("now", now)
                    .setParameter("robotId", rr.getRobotId())
                    .executeUpdate();
            wsBroadcaster.broadcastRobotStatus(rr.getRobotId());
            wsBroadcaster.broadcastExecutionProgress(robotRecipeId, "FAILED", safeDetail, null, null);
        }
    }

    /**
     * 이동(move) 레시피 실행 종료 — cmd/move 회신 STEP_COMPLETED/STEP_FAILED.
     * correlationId = robotRecipeId(숫자). 수동 jog/MOVE_HOME·연속 jog 는 correlationId 가
     * UUID/"jog-" 라 parseLong 에서 걸러진다.
     *
     * <p>의존: topic_reference §4.7 상 cmd/run_program(pickNplace)은 중간 STEP_* 를 방출하지
     * 않고 JOB_* 로만 회신한다. 만약 브릿지가 run_program 도중 robotRecipeId correlationId 로
     * STEP_COMPLETED 를 쏘면 pickNplace 가 첫 스텝에 SUCCESS 로 조기 종료될 수 있음 — 계약
     * 변경 시 본 분기 재검토 필요.
     */
    private void handleMoveExecutionResult(String correlationId, String evtMessageId,
                                           boolean success, EventPayload p, String mqttTopicBase) {
        if (correlationId == null) return;
        long robotRecipeId;
        try {
            robotRecipeId = Long.parseLong(correlationId);
        } catch (NumberFormatException e) {
            return; // jog/수동 명령 — 레시피 실행 아님
        }
        RobotRecipe rr = robotRecipeRepository.findById(robotRecipeId).orElse(null);
        if (rr == null) return;
        if (!firstTerminalDelivery(evtMessageId)) {
            log.debug("duplicate move STEP_{} msgId={} executionId={} — skip",
                    success ? "COMPLETED" : "FAILED", evtMessageId, robotRecipeId);
            return;
        }
        if (success) {
            recordExecutionOutcome(robotRecipeId, rr, true, null, p.stepsExecuted(), "Move completed");
            log.info("MOVE STEP_COMPLETED — executionId={} robot={}", robotRecipeId, mqttTopicBase);
        } else {
            String detail = p.message() != null ? p.message()
                    : (p.errorCode() != null ? p.errorCode() : "");
            recordExecutionOutcome(robotRecipeId, rr, false, detail, null, null);
            log.info("MOVE STEP_FAILED — executionId={} robot={} reason={}", robotRecipeId, mqttTopicBase, detail);
        }
    }

    // ── 내부 헬퍼 ──────────────────────────────────────────────────────────

    private Optional<RobotStatus> findStatus(String mqttTopicBase) {
        return findRobot(mqttTopicBase)
                .flatMap(r -> robotStatusRepository.findById(r.getRobotId()));
    }

    private Optional<Robot> findRobot(String mqttTopicBase) {
        Optional<Robot> robot = robotRepository.findByMqttTopicAndDeletedAtIsNull(mqttTopicBase);
        if (robot.isEmpty()) {
            log.warn("No active robot found for mqttTopic={}", mqttTopicBase);
        }
        return robot;
    }

    private static OperationStatus motionToOperationStatus(String motionState) {
        if (motionState == null) return OperationStatus.IDLE;
        return switch (motionState) {
            case "executing" -> OperationStatus.RUNNING;
            case "error" -> OperationStatus.ERROR;
            default -> OperationStatus.IDLE;
        };
    }

    /** evt/status currentJointAngles → [j1..j6] 리스트. 없으면 null (WS 페이로드 jointPositions=null). */
    private static List<Double> toJointList(JointAngles ja) {
        if (ja == null) return null;
        return Arrays.asList(ja.j1(), ja.j2(), ja.j3(), ja.j4(), ja.j5(), ja.j6());
    }

    /** evt/status TCP pose → [posX,posY,posZ,rotX,rotY,rotZ]. 6개 모두 없으면 null. */
    private static List<Double> toTcpList(StatusPayload p) {
        if (p.currentPosX() == null && p.currentPosY() == null && p.currentPosZ() == null
                && p.currentRotX() == null && p.currentRotY() == null && p.currentRotZ() == null) {
            return null;
        }
        return Arrays.asList(p.currentPosX(), p.currentPosY(), p.currentPosZ(),
                p.currentRotX(), p.currentRotY(), p.currentRotZ());
    }
}
