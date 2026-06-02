package com.omnikit.recipe.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 레시피 실행 로그 (SQL {@code recipe_log}, omni-kit.sql §6 — 정합 후).
 *
 * <p>현재 SQL 에는 status 컬럼이 없다. 실행 단계는 {@code title} 로 시계열 추적
 * ({@code title='RUNNING'/'SUCCESS'/'FAILED'/'STOPPED'/'PAUSED'}).
 * EXEC-001/002 (이지언 #7) 는 {@code robot_recipe_id} 단위로 마지막 log 의 title 을 status 로 매핑한다.
 */
@Entity
@Table(name = "recipe_log")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RecipeLog {

    @Id
    @Column(name = "log_id")
    private Long logId;

    @Column(name = "robot_recipe_id", nullable = false)
    private Long robotRecipeId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(nullable = false)
    private String title;

    @Column(columnDefinition = "TEXT")
    private String content;

    @Column(nullable = false)
    private String severity;

    @Column(nullable = false)
    private String status;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public static RecipeLog create(long logId, long robotRecipeId, UUID userId, String title,
                                   String content, String severity, String status) {
        RecipeLog rl = new RecipeLog();
        rl.logId = logId;
        rl.robotRecipeId = robotRecipeId;
        rl.userId = userId;
        rl.title = title;
        rl.content = content;
        rl.severity = severity;
        rl.status = status;
        rl.createdAt = OffsetDateTime.now();
        return rl;
    }
}
