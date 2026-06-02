package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.lock.AdvisoryLockHelper;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.mqtt.MqttCmdPayloads;
import com.omnikit.mqtt.MqttEnvelope;
import com.omnikit.mqtt.MqttPublisher;
import com.omnikit.robot.dto.RobotCommandDispatch;
import com.omnikit.websocket.WsBroadcaster;
import com.omnikit.robot.dto.RobotCommandRequest;
import com.omnikit.robot.dto.RobotCommandResponse;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotModel;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotModelRepository;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.omnikit.simulator.SimRobotJointMotion;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * ROBOT-004 POST /robots/{robotId}/commands 처리.
 *
 * <p>실행 흐름:
 * <ol>
 *   <li>{@link IdempotencyService} 로 응답 캐시·중복 제어 (스코프 {@code ROBOT_COMMAND})</li>
 *   <li>스코프 검증 (admin=사이트 / manager·operator=group_id ∈ JWT.groups), 미허용→{@code ROBOT_001}</li>
 *   <li>{@code robot_status} 1:1 lookup. 행이 없으면 disconnected/idle 기본값을 합성한다.</li>
 *   <li>Free Drive 활성 중이면 {@code ROBOT_010} (정책 P-ROB-06)</li>
 *   <li>commandType validation + 모델 max 기반 파라미터 sanity. 위반 시 {@code ROBOT_002}</li>
 *   <li>{@link AdvisoryLockHelper#runWithRobotLock} 로 robotId 단위 직렬화 (정책 P-CMN-03)</li>
 *   <li>SIMULATED 디스패치: {@code robot_status} 업데이트 (operation_status 전이)</li>
 *   <li>{@link UserLogService} audit ({@code log_type='ROBOT'})</li>
 * </ol>
 *
 * <p>비범위 (1차 MVP): MQTT 어댑터(HELD), rate limit, WS broadcast, robot_model_features 정밀 검증.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotCommandService {

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotModelRepository robotModelRepository;
    private final AdvisoryLockHelper advisoryLockHelper;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final WsBroadcaster wsBroadcaster;
    private final MqttPublisher mqttPublisher;
    private final SimRobotJointMotion simRobotJointMotion;
    private final RealRobotJogService realRobotJogService;

    @PersistenceContext
    private EntityManager entityManager;

    public RobotCommandResponse execute(JwtClaims requester, Long robotId, RobotCommandRequest req, String idempotencyKey) {
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_COMMAND,
                requester.userId(),
                idempotencyKey,
                RobotCommandResponse.class,
                () -> runTransactional(requester, robotId, req, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotCommandResponse runTransactional(JwtClaims requester, Long robotId, RobotCommandRequest req, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);

        if (status != null && status.isFreeDriveActive()) {
            throw new DomainException(ErrorCode.ROBOT_010, "Robot is in Free Drive; use ROBOT-006 stop to exit");
        }

        RobotModel model = robotModelRepository.findById(robot.getRobotModelId())
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "Model not found for robot"));
        validateParameters(req, model);

        if (robot.isSimulated()) {
            return advisoryLockHelper.runWithRobotLock(robotId, () -> dispatchSimulated(requester, robot, req));
        } else {
            return advisoryLockHelper.runWithRobotLock(robotId, () -> dispatchMqtt(requester, robot, req, idempotencyKey));
        }
    }

    private RobotCommandResponse dispatchSimulated(JwtClaims requester, Robot robot, RobotCommandRequest req) {
        OperationStatus target = req.commandType().simulatedTarget();
        OffsetDateTime now = OffsetDateTime.now();

        int updated = entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, user_id = :userId, updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", target.name())
                .setParameter("userId", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robot.getRobotId())
                .executeUpdate();

        if (updated == 0) {
            log.warn("ROBOT-004 robot_status row missing for robotId={}; SIMULATED dispatch skipped DB update", robot.getRobotId());
        }

        Map<String, Object> auditContent = new LinkedHashMap<>();
        auditContent.put("robotId", robot.getRobotId());
        auditContent.put("commandType", req.commandType().name());
        auditContent.put("executionMode", "SIMULATED");
        auditContent.put("targetOperationStatus", target.name());
        auditContent.put("parameters", req.parameters());

        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "COMMAND_" + req.commandType().name(),
                auditContent,
                Severity.INFO);

        // SIM 키네매틱(B) — JOG_JOINT(절대 6축 deg) / MOVE_HOME 시 목표 설정 →
        // SimRobotJointMotion 이 10Hz 보간하며 jointPositions 를 WS push (3D 구동).
        // JOG_TCP 는 IK 필요 — 본 범위 밖.
        RobotCommandType simCmd = req.commandType();
        Map<String, Object> simParams = req.parameters() != null ? req.parameters() : Map.of();
        if (simCmd == RobotCommandType.JOG_JOINT) {
            List<Double> ja = asDoubleList(simParams.get("jointAngles"));
            if (ja != null && ja.size() >= 6) {
                simRobotJointMotion.setTarget(robot.getRobotId(), new double[]{
                        ja.get(0), ja.get(1), ja.get(2), ja.get(3), ja.get(4), ja.get(5)});
            }
        } else if (simCmd == RobotCommandType.MOVE_HOME) {
            simRobotJointMotion.setTarget(robot.getRobotId(), SimRobotJointMotion.HOME_DEG.clone());
        } else if (simCmd == RobotCommandType.START_JOG_JOINT) {
            // 연속 jog 시작 — params: jointIndex(0~5), direction(1/-1), speed(deg/s, 선택)
            Double ji = asDouble(simParams.get("jointIndex"));
            Double dir = asDouble(simParams.get("direction"));
            simRobotJointMotion.startJog(
                    robot.getRobotId(),
                    ji == null ? -1 : ji.intValue(),
                    dir != null && dir < 0 ? -1 : 1,
                    asDouble(simParams.get("speed")));
        } else if (simCmd == RobotCommandType.STOP_JOG_JOINT) {
            simRobotJointMotion.stopJog(robot.getRobotId());
        }

        wsBroadcaster.broadcastRobotStatus(robot.getRobotId());

        return new RobotCommandResponse(
                robot.getRobotId(),
                req.commandType(),
                "SIMULATED",
                target.name(),
                now,
                null);
    }

    private RobotCommandResponse dispatchMqtt(JwtClaims requester, Robot robot, RobotCommandRequest req, String idempotencyKey) {
        RobotCommandType cmd = req.commandType();

        // PAUSE / RESUME: 1차 MVP 폐기 — 실 로봇 미지원
        if (cmd == RobotCommandType.PAUSE || cmd == RobotCommandType.RESUME) {
            throw new DomainException(ErrorCode.ROBOT_002, "PAUSE/RESUME not supported for real robots (1st MVP deprecated)");
        }

        String base = robot.getMqttTopic(); // e.g. "omnikit/ur5_main"
        Map<String, Object> params = req.parameters() != null ? req.parameters() : Map.of();

        String cmdTopic;
        MqttEnvelope<?> envelope;

        switch (cmd) {
            case MOVE_HOME -> {
                cmdTopic = base + "/cmd/move";
                String homeName = params.containsKey("homeName") ? String.valueOf(params.get("homeName")) : "home";
                envelope = MqttEnvelope.of(idempotencyKey,
                        new MqttCmdPayloads.MovePayload("HOME", null,
                                null, null, null, null, null, null,
                                homeName, asDouble(params.get("speed")), asDouble(params.get("acceleration")), null));
            }
            // STOP/EMERGENCY_STOP 제거 — 정지는 RobotStopService(/robots/{id}/stop,
            // /robots/batch/stop)가 cmd/stop 으로 단독 처리. /commands 경유 중복 경로 폐기.
            case START -> {
                cmdTopic = base + "/cmd/recover";
                String reason = params.containsKey("reason") ? String.valueOf(params.get("reason")) : "USER_REQUEST";
                envelope = MqttEnvelope.of(idempotencyKey, new MqttCmdPayloads.RecoverPayload(reason));
            }
            // 실시간 제어 페이지 jog — 전체 pose 절대값을 매 tick cmd/move_tcp · cmd/move_joint 로 전송
            // (SSOT topic_reference §4.1/§4.2). speed/acceleration 은 프론트 0~100 → 0~1 변환.
            case JOG_TCP -> {
                cmdTopic = base + "/cmd/move_tcp";
                String motionType = params.containsKey("motionType")
                        ? String.valueOf(params.get("motionType")) : "MOVE_J";
                Boolean dryRun = params.get("dryRun") instanceof Boolean b ? b : null;
                envelope = MqttEnvelope.of(idempotencyKey,
                        new MqttCmdPayloads.MoveTcpPayload(null, "MOVE", motionType,
                                asDouble(params.get("posX")), asDouble(params.get("posY")), asDouble(params.get("posZ")),
                                asDouble(params.get("rotX")), asDouble(params.get("rotY")), asDouble(params.get("rotZ")),
                                null, scale01(params.get("speed")), scale01(params.get("acceleration")), dryRun));
            }
            case JOG_JOINT -> {
                cmdTopic = base + "/cmd/move_joint";
                Boolean dryRun = params.get("dryRun") instanceof Boolean b ? b : null;
                envelope = MqttEnvelope.of(idempotencyKey,
                        new MqttCmdPayloads.MoveJointPayload(null,
                                asDoubleList(params.get("jointAngles")),
                                scale01(params.get("speed")), scale01(params.get("acceleration")), dryRun));
            }
            // 연속 jog (옵션 C) — START/STOP 은 짧은 트랜잭션 1회, 실제 cmd/move_joint
            // 스트리밍은 RealRobotJogService 의 @Scheduled 스레드(요청 트랜잭션/advisory
            // lock 밖)가 single-flight 로 수행 → jog 세션이 락을 안 잡음(적체/409 제거).
            case START_JOG_JOINT -> {
                Double ji = asDouble(params.get("jointIndex"));
                Double dir = asDouble(params.get("direction"));
                realRobotJogService.startJog(robot.getRobotId(),
                        ji == null ? -1 : ji.intValue(),
                        dir != null && dir < 0 ? -1 : 1,
                        asDouble(params.get("speed")));
                return new RobotCommandResponse(robot.getRobotId(), cmd, "MQTT",
                        cmd.simulatedTarget().name(), OffsetDateTime.now(), null);
            }
            case STOP_JOG_JOINT -> {
                realRobotJogService.stopJog(robot.getRobotId());
                return new RobotCommandResponse(robot.getRobotId(), cmd, "MQTT",
                        cmd.simulatedTarget().name(), OffsetDateTime.now(), null);
            }
            default -> throw new DomainException(ErrorCode.ROBOT_002, "Unsupported command for real robot: " + cmd);
        }

        mqttPublisher.publish(robot.getRobotId().toString(), cmdTopic, envelope);

        // jog 전용 경량 경로 — 80ms 연속 전송이라 status UPDATE/audit/WS broadcast skip.
        // jog 는 operation_status 를 바꾸지 않음 (evt/status 10Hz 가 권위).
        if (cmd == RobotCommandType.JOG_TCP || cmd == RobotCommandType.JOG_JOINT) {
            return new RobotCommandResponse(robot.getRobotId(), cmd, "MQTT",
                    cmd.simulatedTarget().name(), OffsetDateTime.now(),
                    new RobotCommandDispatch(cmdTopic, envelope.messageId(), envelope.timestamp(),
                            envelope.correlationId(), envelope.payload()));
        }

        // 낙관적 즉시 갱신 — evt/status 10Hz 스트림이 실제 상태로 덮어씀
        OperationStatus target = cmd.simulatedTarget();
        OffsetDateTime now = OffsetDateTime.now();
        int updated = entityManager.createNativeQuery(
                        "UPDATE robot_status SET operation_status = :status, user_id = :userId, updated_at = :now "
                                + "WHERE robot_id = :robotId")
                .setParameter("status", target.name())
                .setParameter("userId", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robot.getRobotId())
                .executeUpdate();

        if (updated == 0) {
            log.warn("ROBOT-004 MQTT: robot_status row missing for robotId={}", robot.getRobotId());
        }

        Map<String, Object> auditContent = new LinkedHashMap<>();
        auditContent.put("robotId", robot.getRobotId());
        auditContent.put("commandType", cmd.name());
        auditContent.put("executionMode", "MQTT");
        auditContent.put("cmdTopic", cmdTopic);
        auditContent.put("correlationId", envelope.correlationId());
        auditContent.put("parameters", req.parameters());

        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "COMMAND_" + cmd.name(),
                auditContent,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robot.getRobotId());

        return new RobotCommandResponse(robot.getRobotId(), cmd, "MQTT", target.name(), now,
                new RobotCommandDispatch(cmdTopic, envelope.messageId(), envelope.timestamp(),
                        envelope.correlationId(), envelope.payload()));
    }

    private Robot loadInScope(JwtClaims requester, Long robotId) {
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        if (!"admin".equals(requester.authority())) {
            List<Long> groups = nonNull(requester.groups());
            if (robot.getGroupId() == null || !groups.contains(robot.getGroupId())) {
                throw new DomainException(ErrorCode.ROBOT_001);
            }
        }
        return robot;
    }

    private void validateParameters(RobotCommandRequest req, RobotModel model) {
        Map<String, Object> params = req.parameters();
        if (params == null) return;
        BigDecimal speed = asBigDecimal(params.get("speed"));
        BigDecimal acceleration = asBigDecimal(params.get("acceleration"));

        if (speed != null && speed.signum() < 0) {
            throw new DomainException(ErrorCode.ROBOT_002, "speed must be non-negative");
        }
        if (acceleration != null && acceleration.signum() < 0) {
            throw new DomainException(ErrorCode.ROBOT_002, "acceleration must be non-negative");
        }
        if (speed != null && model.getMaxTcpSpeedMmS() != null
                && speed.compareTo(model.getMaxTcpSpeedMmS()) > 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "speed " + speed + " exceeds model max " + model.getMaxTcpSpeedMmS());
        }
        if (acceleration != null && model.getMaxTcpAccelerationMmS2() != null
                && acceleration.compareTo(model.getMaxTcpAccelerationMmS2()) > 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "acceleration " + acceleration + " exceeds model max " + model.getMaxTcpAccelerationMmS2());
        }
    }

    private static Double asDouble(Object value) {
        BigDecimal bd = asBigDecimal(value);
        return bd != null ? bd.doubleValue() : null;
    }

    /** 프론트 0~100 scaling → SSOT 0~1 (clamp). null 이면 null → payload 생략(로봇 모델 기본값). */
    private static Double scale01(Object value) {
        Double v = asDouble(value);
        if (v == null) return null;
        double s = v / 100.0;
        return s < 0 ? 0.0 : (s > 1 ? 1.0 : s);
    }

    /** params 의 JSON 배열 → List&lt;Double&gt; (jointAngles). null/비배열 → null. */
    private static List<Double> asDoubleList(Object value) {
        if (!(value instanceof List<?> raw)) return null;
        List<Double> out = new java.util.ArrayList<>(raw.size());
        for (Object o : raw) {
            Double d = asDouble(o);
            if (d == null) {
                throw new DomainException(ErrorCode.ROBOT_002, "Invalid jointAngles element: " + o);
            }
            out.add(d);
        }
        return out;
    }

    private static BigDecimal asBigDecimal(Object value) {
        if (value == null) return null;
        if (value instanceof BigDecimal bd) return bd;
        if (value instanceof Number n) return BigDecimal.valueOf(n.doubleValue());
        if (value instanceof String s && !s.isBlank()) {
            try {
                return new BigDecimal(s.trim());
            } catch (NumberFormatException e) {
                throw new DomainException(ErrorCode.ROBOT_002, "Invalid numeric parameter: " + s);
            }
        }
        return null;
    }

    private static Long firstGroupOrNull(JwtClaims claims) {
        List<Long> groups = claims.groups();
        return groups == null || groups.isEmpty() ? null : groups.get(0);
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }
}
