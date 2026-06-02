package com.omnikit.recipe.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.mqtt.MqttCmdPayloads.MovePayload;
import com.omnikit.mqtt.MqttCmdPayloads.PosPayload;
import com.omnikit.mqtt.MqttCmdPayloads.RunProgramPayload;
import com.omnikit.mqtt.MqttEnvelope;
import com.omnikit.mqtt.MqttPublisher;
import com.omnikit.recipe.dto.JobBatchExecuteRequest;
import com.omnikit.recipe.dto.JobBatchExecuteResponse;
import com.omnikit.recipe.dto.JobExecuteRequest;
import com.omnikit.recipe.dto.JobExecuteResponse;
import com.omnikit.recipe.dto.JobPreviewResponse;
import com.omnikit.recipe.dto.JobStepDto;
import com.omnikit.recipe.dto.JobValidateResponse;
import com.omnikit.recipe.entity.MotionType;
import com.omnikit.recipe.entity.Recipe;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.entity.RecipeStatus;
import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.entity.Waypoint;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.recipe.repository.WaypointRepository;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.omnikit.websocket.WsBroadcaster;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * JOB-006 / JOB-007 / JOB-008 / JOB-009 — 실행·검증·미리보기.
 *
 * <p>실행 매트릭스 (정책 1-a / 4):
 * <ul>
 *   <li>{@code recipe.status=DRAFT} + {@code robot.operation_status=MAINTENANCE} → 시범 실행 OK</li>
 *   <li>{@code recipe.status=PUBLISHED} + {@code robot.operation_status=IDLE} → 정상 실행 OK</li>
 *   <li>그 외 조합 → {@code JOB_006}</li>
 *   <li>{@code recipe.status=ARCHIVED} → {@code JOB_001} (recipe loader 가 차단)</li>
 *   <li>{@code robot.free_drive_active=true} → {@code ROBOT_010}</li>
 * </ul>
 *
 * <p>1차 MVP 권한 스코프: spec({@code robots.userId == requester}) 는 SQL 정합화 후 robot 에 user_id 가 없어
 * 그룹 스코프(admin=사이트 / manager·operator=group) 로 대체. 직접 할당 모델은 후속.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class JobExecutionService {

    private static final String CONFIRM_BATCH = "EXECUTE_SELECTED_ROBOTS";
    private static final int DEFAULT_REPEAT = 1;
    private static final String RECIPE_TYPE_MOVE = "move";
    private static final String RECIPE_TYPE_PICK_N_PLACE = "pickNplace";

    private final RecipeService recipeService;
    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotRecipeRepository robotRecipeRepository;
    private final RecipeLogRepository recipeLogRepository;
    private final WaypointRepository waypointRepository;
    private final IdempotencyService idempotencyService;
    private final WsBroadcaster wsBroadcaster;
    private final MqttPublisher mqttPublisher;

    @PersistenceContext
    private EntityManager entityManager;

    // ============================ JOB-006 단일 실행 ============================

    @Transactional
    public JobExecuteResponse execute(JwtClaims requester, Long recipeId, JobExecuteRequest req, String idempotencyKey) {
        return idempotencyService.execute(
                IdempotencyScope.JOB_EXECUTE,
                requester.userId(),
                idempotencyKey,
                JobExecuteResponse.class,
                () -> executeTransactional(requester, recipeId, req));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public JobExecuteResponse executeTransactional(JwtClaims requester, Long recipeId, JobExecuteRequest req) {
        Recipe recipe = recipeService.loadInSite(requester, recipeId);
        Robot robot = loadRobotInScope(requester, req.robotId());
        RobotStatus status = robotStatusRepository.findById(robot.getRobotId())
                .orElseThrow(() -> new DomainException(ErrorCode.JOB_006, "robot_status missing"));

        JobValidateResponse validation = doValidate(recipe, robot, status);
        if (!validation.valid()) {
            String detail = validation.errors().isEmpty() ? "validation failed"
                    : validation.errors().get(0).code() + ": " + validation.errors().get(0).message();
            throw new DomainException(ErrorCode.JOB_003, detail);
        }

        int repeat = req.repeatCount() == null || req.repeatCount() < 1 ? DEFAULT_REPEAT : req.repeatCount();

        RobotRecipe assignment = robotRecipeRepository
                .findByRobotIdAndRecipeId(robot.getRobotId(), recipe.getRecipeId())
                .orElseGet(() -> robotRecipeRepository.save(
                        RobotRecipe.create(IdGenerator.nextId(), robot.getRobotId(), recipe.getRecipeId(),
                                requester.userId())));
        long robotRecipeId = assignment.getRobotRecipeId();

        // robot_status.operation_status 를 RUNNING 으로 — 단, DRAFT 시범 실행은 MAINTENANCE 유지
        OperationStatus targetStatus = recipe.getStatus() == RecipeStatus.DRAFT
                ? OperationStatus.MAINTENANCE
                : OperationStatus.RUNNING;
        OffsetDateTime now = OffsetDateTime.now();
        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, user_id = :uid, updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", targetStatus.name())
                .setParameter("uid", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robot.getRobotId())
                .executeUpdate();

        recipeLogRepository.save(RecipeLog.create(
                IdGenerator.nextId(),
                robotRecipeId,
                requester.userId(),
                "RUNNING",
                "{\"repeatCount\":" + repeat + ",\"recipeStatus\":\"" + recipe.getStatus() + "\"}",
                "INFO",
                "RUNNING"));

        wsBroadcaster.broadcastRobotStatus(robot.getRobotId());
        wsBroadcaster.broadcastExecutionProgress(robotRecipeId, "RUNNING",
                "Execution started (repeatCount=" + repeat + ")", null, null);

        if (!robot.isSimulated()) {
            // recipeType 분기: move = 단순 이동(cmd/move), pickNplace = 집기-놓기(cmd/run_program).
            // 과거엔 타입 무관 항상 run_program 발행 → move 레시피가 pick&place 로 실행되던 버그.
            // 주의: cmd/move 엔 반복 개념이 없어 move 레시피는 repeatCount 를 적용하지 않는다
            // (고정 target 으로의 재이동은 no-op). repeatCount 는 pickNplace 에만 유효.
            if (RECIPE_TYPE_MOVE.equals(normalizeRecipeType(recipe.getRecipeType()))) {
                mqttPublisher.publish(
                        robot.getRobotId().toString(),
                        robot.getMqttTopic() + "/cmd/move",
                        MqttEnvelope.of(String.valueOf(robotRecipeId),
                                buildMovePayload(recipe)));
            } else {
                mqttPublisher.publish(
                        robot.getRobotId().toString(),
                        robot.getMqttTopic() + "/cmd/run_program",
                        MqttEnvelope.of(String.valueOf(robotRecipeId),
                                buildRunProgramPayload(recipe, repeat, robotRecipeId)));
            }
        }

        return new JobExecuteResponse(
                robotRecipeId,
                robot.getRobotId(),
                robot.getName(),
                recipe.getRecipeId(),
                recipe.getName(),
                "RUNNING",
                repeat,
                now);
    }

    // ============================ JOB-008 배치 실행 ============================

    public JobBatchExecuteResponse executeBatch(JwtClaims requester, Long recipeId,
                                                JobBatchExecuteRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_BATCH.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_BATCH);
        }
        return idempotencyService.execute(
                IdempotencyScope.JOB_EXECUTE,
                requester.userId(),
                idempotencyKey,
                JobBatchExecuteResponse.class,
                () -> executeBatchInternal(requester, recipeId, req));
    }

    private JobBatchExecuteResponse executeBatchInternal(JwtClaims requester, Long recipeId, JobBatchExecuteRequest req) {
        Recipe recipe = recipeService.loadInSite(requester, recipeId);
        List<JobBatchExecuteResponse.Result> results = new ArrayList<>();

        for (Long robotId : req.robotIds()) {
            try {
                JobExecuteResponse single = executeTransactional(
                        requester, recipeId, new JobExecuteRequest(robotId, req.repeatCount()));
                results.add(new JobBatchExecuteResponse.Result(
                        robotId, single.robotName(), true,
                        single.executionId(), single.status(), null));
            } catch (DomainException e) {
                String robotName = robotRepository.findById(robotId).map(Robot::getName).orElse(null);
                results.add(new JobBatchExecuteResponse.Result(
                        robotId, robotName, false, null, "REJECTED",
                        e.getErrorCode().code() + ": " + e.getMessage()));
            } catch (Exception e) {
                log.warn("JOB-008 batch unexpected error robotId={}: {}", robotId, e.getMessage());
                results.add(new JobBatchExecuteResponse.Result(
                        robotId, null, false, null, "REJECTED", "Internal error"));
            }
        }
        return new JobBatchExecuteResponse(recipe.getRecipeId(), recipe.getName(), results);
    }

    // ============================ JOB-007 검증 / JOB-009 미리보기 ============================

    @Transactional(readOnly = true)
    public JobValidateResponse validate(JwtClaims requester, Long recipeId, Long robotId) {
        Recipe recipe = recipeService.loadInSite(requester, recipeId);
        Robot robot = loadRobotInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);
        return doValidate(recipe, robot, status);
    }

    @Transactional(readOnly = true)
    public JobPreviewResponse preview(JwtClaims requester, Long recipeId, Long robotId) {
        Recipe recipe = recipeService.loadInSite(requester, recipeId);
        Robot robot = loadRobotInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);
        List<JobStepDto> steps = recipeService.loadSteps(recipe.getRecipeId());

        JobValidateResponse validation = doValidate(recipe, robot, status);
        int estimated = estimateDurationSeconds(steps);
        return new JobPreviewResponse(
                recipe.getRecipeId(),
                recipe.getName(),
                robot.getRobotId(),
                robot.getName(),
                steps.size(),
                estimated,
                steps,
                validation);
    }

    // ============================ 공통 검증 ============================

    private JobValidateResponse doValidate(Recipe recipe, Robot robot, RobotStatus status) {
        List<JobValidateResponse.Issue> errors = new ArrayList<>();
        List<JobValidateResponse.Issue> warnings = new ArrayList<>();

        // 1. recipe 직접 정의 필수값
        String recipeType = normalizeRecipeType(recipe.getRecipeType());
        if (recipeType == null) {
            errors.add(new JobValidateResponse.Issue("JOB_002", "recipe.recipeType", "recipeType is required"));
        } else {
            if (recipe.getTarget() == null) {
                errors.add(new JobValidateResponse.Issue("JOB_002", "recipe.target", "target is required"));
            }
            if (RECIPE_TYPE_MOVE.equals(recipeType)) {
                if (recipe.getMotionType() == null) {
                    errors.add(new JobValidateResponse.Issue("JOB_002", "recipe.motionType",
                            "motionType is required for move recipe"));
                }
            } else if (RECIPE_TYPE_PICK_N_PLACE.equals(recipeType)) {
                requireInteger(errors, "recipe.approachOffsetZ", recipe.getApproachOffsetZ());
                requireInteger(errors, "recipe.gripWidth", recipe.getGripWidth());
                requireInteger(errors, "recipe.releaseWidth", recipe.getReleaseWidth());
                requireInteger(errors, "recipe.gripForce", recipe.getGripForce());
                if (recipe.getSource() == null) {
                    errors.add(new JobValidateResponse.Issue("JOB_002", "recipe.source",
                            "source is required for pickNplace recipe"));
                }
            }
        }

        // 2. recipe.status × robot.operation_status 매트릭스
        OperationStatus op = status == null ? OperationStatus.IDLE : status.getOperationStatus();
        switch (recipe.getStatus()) {
            case ARCHIVED -> errors.add(
                    new JobValidateResponse.Issue("JOB_001", "recipe.status", "ARCHIVED recipe cannot execute"));
            case DRAFT -> {
                if (op != OperationStatus.MAINTENANCE) {
                    errors.add(new JobValidateResponse.Issue("JOB_006", "robot.operationStatus",
                            "DRAFT recipe requires MAINTENANCE (current " + op + ")"));
                }
            }
            case PUBLISHED -> {
                if (op != OperationStatus.IDLE) {
                    errors.add(new JobValidateResponse.Issue("JOB_006", "robot.operationStatus",
                            "PUBLISHED recipe requires IDLE (current " + op + ")"));
                }
            }
        }

        // 3. Free Drive
        if (status != null && status.isFreeDriveActive()) {
            errors.add(new JobValidateResponse.Issue("ROBOT_010", "robot.freeDriveActive",
                    "Robot is in Free Drive"));
        }

        // 4. waypoint 존재 확인 — pickNplace 의 home 은 선택, target 은 공통 필수.
        if (RECIPE_TYPE_PICK_N_PLACE.equals(recipeType)) {
            validateWaypoint(errors, "recipe.home", recipe.getHome());
            validateWaypoint(errors, "recipe.source", recipe.getSource());
        }
        validateWaypoint(errors, "recipe.target", recipe.getTarget());

        return new JobValidateResponse(errors.isEmpty(), errors, warnings);
    }

    private int estimateDurationSeconds(List<JobStepDto> steps) {
        // 1차 MVP 단순 추정: step 당 2초
        return steps.size() * 2;
    }

    private void validateWaypoint(List<JobValidateResponse.Issue> errors, String field, Long waypointId) {
        if (waypointId == null) return;
        if (!waypointRepository.existsById(waypointId)) {
            errors.add(new JobValidateResponse.Issue("JOB_004", field, "waypoint not found: " + waypointId));
        }
    }

    private String normalizeRecipeType(String recipeType) {
        if (recipeType == null || recipeType.isBlank()) return null;
        String normalized = recipeType.replaceAll("[\\s_-]", "").toLowerCase();
        if ("move".equals(normalized)) return RECIPE_TYPE_MOVE;
        if ("picknplace".equals(normalized) || "pickplace".equals(normalized)) return RECIPE_TYPE_PICK_N_PLACE;
        return null;
    }

    private void requireInteger(List<JobValidateResponse.Issue> errors, String field, Integer value) {
        if (value == null) {
            errors.add(new JobValidateResponse.Issue("JOB_002", field, field + " is required"));
        } else if (value < 0) {
            errors.add(new JobValidateResponse.Issue("JOB_004", field, field + " must be >= 0"));
        }
    }

    private RunProgramPayload buildRunProgramPayload(Recipe recipe, int repeat, long robotRecipeId) {
        PosPayload source = toPos(recipe.getSource());
        PosPayload target = toPos(recipe.getTarget());
        String homeName = recipe.getHome() == null
                ? "home"
                : waypointRepository.findById(recipe.getHome()).map(Waypoint::getName).orElse("home");

        return new RunProgramPayload(
                String.valueOf(robotRecipeId), recipe.getName(),
                source, target, homeName,
                value(recipe.getApproachOffsetZ(), 50.0),
                0.3,
                0.3,
                value(recipe.getGripWidth(), 30.0),
                value(recipe.getReleaseWidth(), 70.0),
                value(recipe.getGripForce(), 40.0),
                repeat);
    }

    /**
     * move 레시피 → cmd/move payload. target waypoint 로 motionType(MOVEL/MOVEJ) 단순 이동.
     * target 은 doValidate 에서 NOT NULL + waypoint 존재 검증됨(여기 도달 시 보장).
     */
    private MovePayload buildMovePayload(Recipe recipe) {
        PosPayload target = toPos(recipe.getTarget());
        if (target == null) {
            throw new DomainException(ErrorCode.JOB_003, "move recipe target waypoint missing");
        }
        String motionType = recipe.getMotionType() == MotionType.MOVEJ ? "MOVE_J" : "MOVE_L";
        return new MovePayload(
                "MOVE",
                motionType,
                target.posX(), target.posY(), target.posZ(),
                target.rotX(), target.rotY(), target.rotZ(),
                null,   // homeName — HOME 액션 아님
                0.3,    // speed (0~1) — run_program 과 동일 기본
                0.3,    // acceleration (0~1)
                null);  // dryRun
    }

    private PosPayload toPos(Long waypointId) {
        if (waypointId == null) return null;
        return waypointRepository.findById(waypointId)
                .map(w -> new PosPayload(
                        w.getPosX().doubleValue(), w.getPosY().doubleValue(), w.getPosZ().doubleValue(),
                        w.getRotX().doubleValue(), w.getRotY().doubleValue(), w.getRotZ().doubleValue()))
                .orElse(null);
    }

    private double value(Integer value, double fallback) {
        return value == null ? fallback : value.doubleValue();
    }

    private Robot loadRobotInScope(JwtClaims requester, Long robotId) {
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        if (!"admin".equals(requester.authority())) {
            List<Long> groups = requester.groups() == null ? List.of() : requester.groups();
            if (robot.getGroupId() == null || !groups.contains(robot.getGroupId())) {
                throw new DomainException(ErrorCode.AUTH_009, "robot out of group scope");
            }
        }
        return robot;
    }
}
