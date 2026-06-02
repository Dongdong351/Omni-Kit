package com.omnikit.dashboard.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.dashboard.dto.DashboardSummary;
import com.omnikit.recipe.entity.Recipe;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RecipeRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotModel;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotModelRepository;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import jakarta.persistence.criteria.Predicate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * DASH-001 GET /dashboard/summary — 메인 대시보드 요약.
 *
 * <p>1차 MVP: admin/manager/operator 모두 사이트 범위 조회 가능. {@code robots[]} 는 권한 스코프(admin=site /
 * manager·operator=group) 로 필터된다. {@code recentLogs} 는 user_log + recipe_log 최신 10건. {@code recentAlerts}
 * 는 알림 도메인 부재로 빈 배열 (2차 MVP).
 */
@Service
@RequiredArgsConstructor
public class DashboardService {

    private static final int RECENT_LOG_LIMIT = 10;

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotModelRepository robotModelRepository;
    private final RobotRecipeRepository robotRecipeRepository;
    private final RecipeRepository recipeRepository;
    private final RecipeLogRepository recipeLogRepository;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional(readOnly = true)
    public DashboardSummary summary(JwtClaims requester, Long selectedRobotIdParam) {
        Long siteId = requester.siteId();
        if (siteId == null) {
            throw new DomainException(ErrorCode.AUTH_002, "site context missing");
        }
        boolean isAdmin = "admin".equals(requester.authority());
        List<Long> scopedGroups = isAdmin ? List.of() : nonNull(requester.groups());

        if (!isAdmin && scopedGroups.isEmpty()) {
            return new DashboardSummary(null, List.of(), null, null, List.of(), List.of());
        }

        Specification<Robot> spec = (root, q, cb) -> {
            List<Predicate> p = new ArrayList<>();
            p.add(cb.isNull(root.get("deletedAt")));
            if (!isAdmin) {
                p.add(root.get("groupId").in(scopedGroups));
            }
            return cb.and(p.toArray(new Predicate[0]));
        };
        List<Robot> robots = robotRepository.findAll(spec);
        if (robots.isEmpty()) {
            return new DashboardSummary(null, List.of(), null, null, loadRecentLogs(scopedGroups, isAdmin), List.of());
        }

        Set<Long> robotIds = robots.stream().map(Robot::getRobotId).collect(Collectors.toSet());
        Set<Long> modelIds = robots.stream().map(Robot::getRobotModelId).collect(Collectors.toSet());
        Map<Long, RobotStatus> statuses = robotStatusRepository.findAllById(robotIds).stream()
                .collect(Collectors.toMap(RobotStatus::getRobotId, Function.identity()));
        Map<Long, RobotModel> models = robotModelRepository.findAllById(modelIds).stream()
                .collect(Collectors.toMap(RobotModel::getRobotModelId, Function.identity()));

        List<DashboardSummary.RobotRow> robotRows = robots.stream()
                .map(r -> {
                    RobotStatus s = statuses.get(r.getRobotId());
                    RobotModel m = models.get(r.getRobotModelId());
                    return new DashboardSummary.RobotRow(
                            r.getRobotId(),
                            r.getName(),
                            r.getRobotModelId(),
                            m == null ? null : m.getModelName(),
                            s == null ? "DISCONNECTED" : (s.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED"),
                            s == null ? "IDLE" : s.getOperationStatus().name());
                })
                .sorted(Comparator.comparing(DashboardSummary.RobotRow::robotId))
                .toList();

        Long selectedRobotId = selectedRobotIdParam != null
                && robotIds.contains(selectedRobotIdParam) ? selectedRobotIdParam : robotRows.get(0).robotId();

        RobotStatus selStatus = statuses.get(selectedRobotId);
        DashboardSummary.CurrentExecution currentExecution = loadCurrentExecution(selectedRobotId);
        DashboardSummary.CurrentRobotStatus currentRobotStatus = selStatus == null ? null
                : new DashboardSummary.CurrentRobotStatus(
                        selectedRobotId,
                        selStatus.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED",
                        selStatus.getOperationStatus().name(),
                        currentExecution == null ? null : currentExecution.executionId(),
                        selStatus.getUpdatedAt());

        return new DashboardSummary(
                selectedRobotId,
                robotRows,
                currentRobotStatus,
                currentExecution,
                loadRecentLogs(scopedGroups, isAdmin),
                List.of());
    }

    private DashboardSummary.CurrentExecution loadCurrentExecution(Long robotId) {
        @SuppressWarnings("unchecked")
        List<Object[]> rows = entityManager.createNativeQuery(
                "SELECT rr.robot_recipe_id, rr.recipe_id "
                        + "FROM robot_recipe rr "
                        + "WHERE rr.robot_id = :robotId "
                        + "ORDER BY rr.created_at DESC LIMIT 1")
                .setParameter("robotId", robotId)
                .getResultList();
        if (rows.isEmpty()) return null;
        Object[] row = rows.get(0);
        Long executionId = ((Number) row[0]).longValue();
        Long recipeId = ((Number) row[1]).longValue();
        RobotRecipe rr = robotRecipeRepository.findById(executionId).orElse(null);
        if (rr == null) return null;
        Recipe recipe = recipeRepository.findById(recipeId).orElse(null);
        Robot robot = robotRepository.findById(robotId).orElse(null);
        RecipeLog last = recipeLogRepository.findTopByRobotRecipeIdOrderByCreatedAtDesc(executionId).orElse(null);
        String status = last == null ? "RUNNING" : last.getTitle();

        // 종료 상태이면 currentExecution 으로 노출하지 않음
        if (Set.of("SUCCESS", "FAILED", "STOPPED", "STALE").contains(status)) {
            return null;
        }
        return new DashboardSummary.CurrentExecution(
                executionId,
                robotId,
                robot == null ? null : robot.getName(),
                recipeId,
                recipe == null ? null : recipe.getName(),
                status,
                rr.getCreatedAt());
    }

    private List<DashboardSummary.LogEntry> loadRecentLogs(List<Long> scopedGroups, boolean isAdmin) {
        List<DashboardSummary.LogEntry> entries = new ArrayList<>();

        // user_log
        @SuppressWarnings("unchecked")
        org.hibernate.query.NativeQuery<Object[]> userLogQuery = entityManager.createNativeQuery(
                "SELECT log_type, title, content, severity, created_at "
                        + "FROM user_log "
                        + (isAdmin ? "" : "WHERE group_id = ANY(:groups) ")
                        + "ORDER BY created_at DESC LIMIT :lim")
                .setParameter("lim", RECENT_LOG_LIMIT)
                .unwrap(org.hibernate.query.NativeQuery.class);
        if (!isAdmin) {
            userLogQuery.setParameter("groups", scopedGroups.toArray(new Long[0]));
        }
        List<Object[]> userLogs = userLogQuery.getResultList();
        for (Object[] r : userLogs) {
            entries.add(new DashboardSummary.LogEntry(
                    (String) r[0],
                    (String) r[1],
                    (String) r[2],
                    (String) r[3],
                    toOffset(r[4])));
        }

        // recipe_log (최근)
        @SuppressWarnings("unchecked")
        List<Object[]> recipeLogs = entityManager.createNativeQuery(
                "SELECT title, content, severity, created_at "
                        + "FROM recipe_log ORDER BY created_at DESC LIMIT :lim")
                .setParameter("lim", RECENT_LOG_LIMIT)
                .getResultList();
        for (Object[] r : recipeLogs) {
            entries.add(new DashboardSummary.LogEntry(
                    "RECIPE",
                    (String) r[0],
                    (String) r[1],
                    (String) r[2],
                    toOffset(r[3])));
        }

        // 합치고 최신 N개로 자르기
        entries.sort(Comparator.comparing(DashboardSummary.LogEntry::createdAt,
                Comparator.nullsLast(Comparator.reverseOrder())));
        return entries.stream().limit(RECENT_LOG_LIMIT).toList();
    }

    private static OffsetDateTime toOffset(Object value) {
        if (value == null) return null;
        if (value instanceof OffsetDateTime o) return o;
        if (value instanceof java.sql.Timestamp t) return t.toInstant().atOffset(java.time.ZoneOffset.UTC);
        return null;
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }
}
