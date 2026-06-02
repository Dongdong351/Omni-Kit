package com.omnikit.recipe.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.recipe.dto.ExecutionDetail;
import com.omnikit.recipe.dto.ExecutionStepLog;
import com.omnikit.recipe.dto.ExecutionSummary;
import com.omnikit.recipe.entity.Recipe;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RecipeRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.repository.RobotRepository;
import jakarta.persistence.criteria.Predicate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * EXEC-001 / EXEC-002 — 실행 이력 조회.
 *
 * <p>출처: {@code robot_recipe} 행을 executionId 단위로 그룹핑하고, 같은 그룹의 마지막
 * {@code recipe_log.title} 을 status 로 직접 매핑 (정책 — 추론 X).
 *
 * <p>권한: admin/manager 만. operator 는 {@code AUTH_009}. admin=사이트 전체 / manager=본인 그룹 로봇만.
 * 1차 MVP 단일 사이트 가정(user-3-b) 이라 admin 의 사이트 필터는 robot.group_id NULL 포함 모두 허용.
 *
 * <p>{@code repeatCount} 는 JOB-006 가 RUNNING 로그 INSERT 시 {@code content} JSON 에 기록한 값을 파싱한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class ExecutionService {

    private static final Set<String> TERMINAL_TITLES = Set.of("SUCCESS", "FAILED", "STOPPED", "STALE");
    private static final String RUNNING_TITLE = "RUNNING";

    private final RobotRecipeRepository robotRecipeRepository;
    private final RecipeLogRepository recipeLogRepository;
    private final RobotRepository robotRepository;
    private final RecipeRepository recipeRepository;
    private final ObjectMapper objectMapper;

    @Transactional(readOnly = true)
    public Page<ExecutionSummary> list(JwtClaims requester, ExecutionQuery query, Pageable pageable) {
        requireAdminOrManager(requester);
        boolean isAdmin = "admin".equals(requester.authority());
        List<Long> scopedGroups = isAdmin ? List.of() : nonNull(requester.groups());
        if (!isAdmin && scopedGroups.isEmpty()) {
            return Page.empty(pageable);
        }

        Page<RobotRecipe> page = robotRecipeRepository.findAll(buildSpec(query, isAdmin, scopedGroups), pageable);
        List<RobotRecipe> rows = page.getContent();
        if (rows.isEmpty()) {
            return page.map(rr -> null);
        }

        Set<Long> robotIds = rows.stream().map(RobotRecipe::getRobotId).collect(Collectors.toSet());
        Set<Long> recipeIds = rows.stream().map(RobotRecipe::getRecipeId).collect(Collectors.toSet());
        Map<Long, Robot> robots = robotRepository.findAllById(robotIds).stream()
                .filter(r -> isAdmin || (r.getGroupId() != null && scopedGroups.contains(r.getGroupId())))
                .collect(Collectors.toMap(Robot::getRobotId, Function.identity()));
        Map<Long, Recipe> recipes = recipeRepository.findAllById(recipeIds).stream()
                .collect(Collectors.toMap(Recipe::getRecipeId, Function.identity()));

        List<ExecutionSummary> mapped = new ArrayList<>(rows.size());
        for (RobotRecipe rr : rows) {
            Robot robot = robots.get(rr.getRobotId());
            if (robot == null) continue; // 스코프 외 robot 제외
            Recipe recipe = recipes.get(rr.getRecipeId());
            ExecMeta meta = loadMeta(rr.getRobotRecipeId(), rr.getCreatedAt());
            if (query.status() != null && !query.status().equalsIgnoreCase(meta.statusTitle)) continue;
            mapped.add(new ExecutionSummary(
                    rr.getRobotRecipeId(),
                    rr.getRobotId(),
                    robot.getName(),
                    rr.getRecipeId(),
                    recipe == null ? null : recipe.getName(),
                    meta.statusTitle,
                    meta.repeatCount,
                    meta.startedAt,
                    meta.endedAt));
        }
        return new org.springframework.data.domain.PageImpl<>(mapped, pageable, page.getTotalElements());
    }

    @Transactional(readOnly = true)
    public ExecutionDetail detail(JwtClaims requester, Long executionId) {
        requireAdminOrManager(requester);
        RobotRecipe rr = robotRecipeRepository.findById(executionId)
                .orElseThrow(() -> new DomainException(ErrorCode.EXEC_001));

        Robot robot = robotRepository.findById(rr.getRobotId())
                .orElseThrow(() -> new DomainException(ErrorCode.EXEC_001));
        boolean isAdmin = "admin".equals(requester.authority());
        if (!isAdmin) {
            List<Long> groups = nonNull(requester.groups());
            if (robot.getGroupId() == null || !groups.contains(robot.getGroupId())) {
                throw new DomainException(ErrorCode.EXEC_001);
            }
        }
        Recipe recipe = recipeRepository.findById(rr.getRecipeId()).orElse(null);

        List<RecipeLog> logs = recipeLogRepository.findAllByRobotRecipeIdOrderByCreatedAtAsc(executionId);
        ExecMeta meta = computeMeta(logs, rr.getCreatedAt());

        List<ExecutionStepLog> stepLogs = logs.stream()
                .map(l -> new ExecutionStepLog(
                        l.getLogId(),
                        l.getTitle(),
                        l.getSeverity(),
                        l.getUserId(),
                        l.getContent(),
                        l.getCreatedAt()))
                .toList();

        String resultMessage = logs.isEmpty() ? null : logs.get(logs.size() - 1).getContent();

        return new ExecutionDetail(
                rr.getRobotRecipeId(),
                rr.getRobotId(),
                robot.getName(),
                rr.getRecipeId(),
                recipe == null ? null : recipe.getName(),
                meta.statusTitle,
                meta.repeatCount,
                meta.startedAt,
                meta.endedAt,
                logs.isEmpty() ? rr.getUserId() : logs.get(0).getUserId(),
                resultMessage,
                stepLogs);
    }

    // ============================ helpers ============================

    private Specification<RobotRecipe> buildSpec(ExecutionQuery query, boolean isAdmin, List<Long> scopedGroups) {
        return (root, q, cb) -> {
            List<Predicate> p = new ArrayList<>();
            if (query.robotId() != null) p.add(cb.equal(root.get("robotId"), query.robotId()));
            if (query.recipeId() != null) p.add(cb.equal(root.get("recipeId"), query.recipeId()));
            if (query.from() != null) p.add(cb.greaterThanOrEqualTo(root.get("createdAt"), query.from()));
            if (query.to() != null) p.add(cb.lessThanOrEqualTo(root.get("createdAt"), query.to()));
            // 그룹 스코프 필터링은 사후 robot lookup 으로 처리 (robot_recipe 자체에 group_id 없음)
            return cb.and(p.toArray(new Predicate[0]));
        };
    }

    private ExecMeta loadMeta(Long robotRecipeId, OffsetDateTime fallbackStartedAt) {
        // 1차 단순 구현 — N+1 발생, 1차 MVP 허용
        RecipeLog last = recipeLogRepository.findTopByRobotRecipeIdOrderByCreatedAtDesc(robotRecipeId).orElse(null);
        RecipeLog firstRunning = recipeLogRepository
                .findFirstByRobotRecipeIdAndTitleOrderByCreatedAtAsc(robotRecipeId, RUNNING_TITLE).orElse(null);
        return buildMeta(firstRunning, last, fallbackStartedAt);
    }

    private ExecMeta computeMeta(List<RecipeLog> ordered, OffsetDateTime fallbackStartedAt) {
        RecipeLog firstRunning = ordered.stream()
                .filter(l -> RUNNING_TITLE.equalsIgnoreCase(l.getTitle()))
                .findFirst().orElse(null);
        RecipeLog last = ordered.isEmpty() ? null : ordered.get(ordered.size() - 1);
        return buildMeta(firstRunning, last, fallbackStartedAt);
    }

    private ExecMeta buildMeta(RecipeLog firstRunning, RecipeLog last, OffsetDateTime fallbackStartedAt) {
        ExecMeta m = new ExecMeta();
        m.statusTitle = last == null ? RUNNING_TITLE : last.getTitle();
        m.startedAt = firstRunning != null ? firstRunning.getCreatedAt() : fallbackStartedAt;
        m.endedAt = (last != null && TERMINAL_TITLES.contains(last.getTitle())) ? last.getCreatedAt() : null;
        m.repeatCount = firstRunning == null ? null : parseRepeatCount(firstRunning.getContent());
        return m;
    }

    private Integer parseRepeatCount(String json) {
        if (json == null || json.isBlank()) return null;
        try {
            JsonNode n = objectMapper.readTree(json);
            JsonNode v = n.path("repeatCount");
            return v.isMissingNode() || v.isNull() ? null : v.asInt();
        } catch (Exception e) {
            return null;
        }
    }

    private static void requireAdminOrManager(JwtClaims requester) {
        if (!"admin".equals(requester.authority()) && !"manager".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "operator cannot access executions");
        }
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }

    private static class ExecMeta {
        String statusTitle;
        OffsetDateTime startedAt;
        OffsetDateTime endedAt;
        Integer repeatCount;
    }

    public record ExecutionQuery(
            Long robotId,
            Long recipeId,
            String status,
            OffsetDateTime from,
            OffsetDateTime to,
            String recipeName) {
    }
}
