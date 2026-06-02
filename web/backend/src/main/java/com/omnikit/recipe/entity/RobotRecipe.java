package com.omnikit.recipe.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 로봇-레시피 실행 매핑 (SQL {@code robot_recipe}, omni-kit.sql §5).
 *
 * <p>{@code robot_recipe_id} = 실행 식별자(EXEC-001 executionId). {@code user_id} 는 실행자(triggeredBy).
 */
@Entity
@Table(name = "robot_recipe")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RobotRecipe {

    @Id
    @Column(name = "robot_recipe_id")
    private Long robotRecipeId;

    @Column(name = "robot_id", nullable = false)
    private Long robotId;

    @Column(name = "recipe_id", nullable = false)
    private Long recipeId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public static RobotRecipe create(long robotRecipeId, long robotId, long recipeId, UUID userId) {
        RobotRecipe rr = new RobotRecipe();
        rr.robotRecipeId = robotRecipeId;
        rr.robotId = robotId;
        rr.recipeId = recipeId;
        rr.userId = userId;
        rr.createdAt = OffsetDateTime.now();
        return rr;
    }
}
