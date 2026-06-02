package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.robot.dto.AdminRobotRegisterRequest;
import com.omnikit.robot.dto.AdminRobotResponse;
import com.omnikit.robot.dto.AdminRobotSimulatedRegisterRequest;
import com.omnikit.robot.dto.AdminRobotUpdateRequest;
import com.omnikit.robot.dto.RobotSummary;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotModel;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotModelRepository;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.OffsetDateTime;
import java.util.regex.Pattern;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * ROBOT-010 / ROBOT-011 / ROBOT-014 admin 전용 로봇 마스터 CRUD.
 *
 * <p>{@code robot_id}, {@code robot_status} 행은 application 이 동시 생성. {@code uq_robot_serial_active} +
 * 그룹 내 name UNIQUE 충돌은 사전 검사로 {@code ROBOT_005} 변환.
 */
@Service
@RequiredArgsConstructor
public class AdminRobotService {

    private static final String SIM_PREFIX = "SIM-";
    // 실로봇 mqtt_topic 은 요청값이 아니라 시리얼에서 결정적 파생(omnikit/{serial}).
    // 로봇팀이 자기 시리얼 + 동일 규칙만으로 web_bridge 토픽을 독립 산출 → 등록 후 핸드오프 불필요.
    // MqttEvtRouter 가 omnikit/{seg}/evt/{type} 단일 세그먼트로 파싱하므로 시리얼은
    // 토픽-safe([A-Za-z0-9_-]) 강제 (sanitize 모호성·규칙 불일치 제거).
    private static final Pattern SERIAL_TOPIC_SAFE = Pattern.compile("^[A-Za-z0-9_-]+$");

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotModelRepository robotModelRepository;

    @PersistenceContext
    private EntityManager entityManager;

    /**
     * ROBOT-010 — 실제 로봇 등록. 초기 상태 DISCONNECTED / IDLE.
     *
     * <p>{@code mqtt_topic} 은 요청값을 쓰지 않고 시리얼에서 강제 파생({@code omnikit/{serialNumber}}).
     * 요청 {@code req.mqttTopic()} 는 무시된다. 로봇팀은 동일 규칙으로 자기 시리얼만 알면 토픽을
     * 독립 산출 가능(등록 후 핸드오프 불필요). 시리얼이 토픽-safe 아니면 {@code SYS_003}.
     */
    @Transactional
    public AdminRobotResponse register(JwtClaims requester, AdminRobotRegisterRequest req) {
        requireAdmin(requester);
        return registerInternal(requester.userId(), req.groupId(), req.robotModelId(), req.serialNumber(), req.name(),
                deriveMqttTopic(req.serialNumber()), req.firmwareVersion(), req.installedAt(), req.lastMaintenanceAt(),
                false /* initialConnection */);
    }

    /**
     * Dev/QA 전용 — robot_status 의 operation_status + connection_status 를 권위적으로 강제 변경한다.
     * 정상 흐름(MQTT evt/setFault/setMaintenance)으로는 만들기 까다로운 조합(예: ERROR + DISCONNECTED) 을
     * 데모/시뮬레이션 환경에서 즉시 구성하기 위한 admin 전용 경로. user_log/audit 은 의도적으로 누락.
     */
    @Transactional
    public void applyDevStatus(JwtClaims requester, Long robotId, String operationStatusRaw, Boolean connectionStatus) {
        requireAdmin(requester);
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.getDeletedAt() != null) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        OperationStatus op;
        try {
            op = OperationStatus.valueOf(operationStatusRaw);
        } catch (IllegalArgumentException | NullPointerException e) {
            throw new DomainException(ErrorCode.ROBOT_002, "invalid operationStatus");
        }
        boolean conn = Boolean.TRUE.equals(connectionStatus);
        int updated = entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, "
                        + "connection_status = :conn, updated_at = :now WHERE robot_id = :robotId")
                .setParameter("status", op.name())
                .setParameter("conn", conn)
                .setParameter("now", OffsetDateTime.now())
                .setParameter("robotId", robotId)
                .executeUpdate();
        if (updated == 0) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
    }

    /** ROBOT-014 — SIMULATED 로봇 등록. 초기 상태 CONNECTED / IDLE (즉시 시뮬레이션 가능). */
    @Transactional
    public AdminRobotResponse registerSimulated(JwtClaims requester, AdminRobotSimulatedRegisterRequest req) {
        requireAdmin(requester);
        if (!req.serialNumber().startsWith(SIM_PREFIX)) {
            throw new DomainException(ErrorCode.SYS_003, "serialNumber must start with '" + SIM_PREFIX + "'");
        }
        return registerInternal(requester.userId(), req.groupId(), req.robotModelId(), req.serialNumber(), req.name(),
                null /* mqttTopic */, req.firmwareVersion(), null, null,
                true /* initialConnection */);
    }

    private AdminRobotResponse registerInternal(java.util.UUID requesterId,
                                                Long groupId, Long robotModelId, String serialNumber, String name,
                                                String mqttTopic, String firmwareVersion,
                                                OffsetDateTime installedAt, OffsetDateTime lastMaintenanceAt,
                                                boolean initialConnection) {
        RobotModel model = robotModelRepository.findById(robotModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_006));
        if (model.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_006);
        }

        if (robotRepository.existsBySerialNumberAndDeletedAtIsNull(serialNumber)) {
            throw new DomainException(ErrorCode.ROBOT_005, "serialNumber already exists in active set");
        }
        if (groupId != null
                && robotRepository.existsByGroupIdAndNameAndDeletedAtIsNull(groupId, name)) {
            throw new DomainException(ErrorCode.ROBOT_005, "Robot name already used in group");
        }
        // mqtt_topic 은 로봇별 MQTT 라우팅 키 — 활성 로봇 간 중복 금지(교차제어 방지).
        // SIM 로봇(mqttTopic == null)은 검사 제외 (MQTT 미사용, 부분 인덱스도 NULL 제외).
        if (mqttTopic != null && !mqttTopic.isBlank()
                && robotRepository.existsByMqttTopicAndDeletedAtIsNull(mqttTopic)) {
            throw new DomainException(ErrorCode.ROBOT_005, "mqttTopic already used by another active robot");
        }

        long robotId = IdGenerator.nextId();
        Robot robot = Robot.newRegistration(robotId, groupId, robotModelId, serialNumber, name,
                mqttTopic, firmwareVersion, installedAt, lastMaintenanceAt);
        robotRepository.save(robot);

        // robot_status 1:1 행 생성 (native — user_id NOT NULL 제약을 시스템 sentinel 로는 채울 수 없어 NULL 이슈 회피로
        // 등록자 user_id 를 owner 로 기록)
        OffsetDateTime now = OffsetDateTime.now();
        entityManager.createNativeQuery(
                "INSERT INTO robot_status (robot_id, user_id, connection_status, operation_status, updated_at) "
                        + "VALUES (:robotId, :userId, :connected, :status, :now)")
                .setParameter("robotId", robotId)
                .setParameter("userId", requesterId)
                .setParameter("connected", initialConnection)
                .setParameter("status", OperationStatus.IDLE.name())
                .setParameter("now", now)
                .executeUpdate();

        robotRepository.flush();
        Robot reloaded = robotRepository.findById(robotId).orElse(robot);
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);

        return toResponse(reloaded, model, status);
    }

    /** ROBOT-011 — admin 마스터 수정 (PATCH-like). 운영 가드 + 시리얼 prefix 전환 거부. */
    @Transactional
    public AdminRobotResponse update(JwtClaims requester, Long robotId, AdminRobotUpdateRequest req) {
        requireAdmin(requester);
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }

        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);
        boolean changingModelOrGroup = (req.robotModelId() != null && !req.robotModelId().equals(robot.getRobotModelId()))
                || (req.groupId() != null && !req.groupId().equals(robot.getGroupId()));
        if (status != null && changingModelOrGroup && status.getOperationStatus() == OperationStatus.RUNNING) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Cannot change robotModelId/groupId while RUNNING — enter MAINTENANCE first");
        }

        if (req.serialNumber() != null) {
            boolean currentIsSim = robot.getSerialNumber() != null && robot.getSerialNumber().startsWith(SIM_PREFIX);
            boolean newIsSim = req.serialNumber().startsWith(SIM_PREFIX);
            if (currentIsSim != newIsSim) {
                throw new DomainException(ErrorCode.ROBOT_002,
                        "SIM- prefix transition is not allowed (real ↔ simulated)");
            }
            if (!req.serialNumber().equals(robot.getSerialNumber())
                    && robotRepository.existsBySerialNumberAndDeletedAtIsNullAndRobotIdNot(req.serialNumber(), robotId)) {
                throw new DomainException(ErrorCode.ROBOT_005, "serialNumber already exists in active set");
            }
        }

        Long targetGroup = req.groupId() != null ? req.groupId() : robot.getGroupId();
        String targetName = req.name() != null ? req.name() : robot.getName();
        if (targetGroup != null
                && robotRepository.existsByGroupIdAndNameAndDeletedAtIsNullAndRobotIdNot(targetGroup, targetName, robotId)) {
            throw new DomainException(ErrorCode.ROBOT_005, "Robot name already used in group");
        }
        // mqtt_topic 변경 시 다른 활성 로봇과 충돌 금지(자기 자신 제외). null/blank = 미변경 → skip.
        if (req.mqttTopic() != null && !req.mqttTopic().isBlank()
                && !req.mqttTopic().equals(robot.getMqttTopic())
                && robotRepository.existsByMqttTopicAndDeletedAtIsNullAndRobotIdNot(req.mqttTopic(), robotId)) {
            throw new DomainException(ErrorCode.ROBOT_005, "mqttTopic already used by another active robot");
        }

        if (req.robotModelId() != null) {
            RobotModel newModel = robotModelRepository.findById(req.robotModelId())
                    .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_006));
            if (newModel.isDeleted()) {
                throw new DomainException(ErrorCode.ROBOT_006);
            }
        }

        robot.updateAdminMeta(
                req.groupId(),
                req.robotModelId(),
                req.serialNumber(),
                req.name(),
                req.mqttTopic(),
                req.firmwareVersion(),
                req.installedAt(),
                req.lastMaintenanceAt());
        robotRepository.saveAndFlush(robot);

        RobotModel model = robotModelRepository.findById(robot.getRobotModelId()).orElse(null);
        RobotStatus reloadedStatus = robotStatusRepository.findById(robotId).orElse(null);
        return toResponse(robot, model, reloadedStatus);
    }

    private AdminRobotResponse toResponse(Robot robot, RobotModel model, RobotStatus status) {
        return new AdminRobotResponse(
                robot.getRobotId(),
                robot.getGroupId(),
                robot.getRobotModelId(),
                model == null ? null : new RobotSummary.Model(model.getManufacturer(), model.getModelName()),
                robot.getSerialNumber(),
                robot.getName(),
                robot.getMqttTopic(),
                robot.getFirmwareVersion(),
                robot.getInstalledAt(),
                robot.getLastMaintenanceAt(),
                status != null && status.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED",
                status != null ? status.getOperationStatus().name() : OperationStatus.IDLE.name(),
                status != null ? status.getUpdatedAt() : null,
                robot.isSimulated(),
                robot.getCreatedAt(),
                robot.getUpdatedAt());
    }

    private static void requireAdmin(JwtClaims requester) {
        if (!"admin".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
    }

    /** 시리얼 → MQTT 토픽 결정적 파생. 토픽-safe([A-Za-z0-9_-]) 위반 시 등록 거부(SYS_003). */
    private static String deriveMqttTopic(String serialNumber) {
        if (serialNumber == null || !SERIAL_TOPIC_SAFE.matcher(serialNumber).matches()) {
            throw new DomainException(ErrorCode.SYS_003,
                    "serialNumber must match [A-Za-z0-9_-]+ (MQTT topic 파생용)");
        }
        return "omnikit/" + serialNumber;
    }

}
