package com.omnikit.recipe.repository;

import com.omnikit.recipe.entity.RecipeLog;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

public interface RecipeLogRepository extends JpaRepository<RecipeLog, Long> {

    Optional<RecipeLog> findTopByRobotRecipeIdOrderByCreatedAtDesc(Long robotRecipeId);

    Optional<RecipeLog> findFirstByRobotRecipeIdAndTitleOrderByCreatedAtAsc(Long robotRecipeId, String title);

    List<RecipeLog> findAllByRobotRecipeIdOrderByCreatedAtAsc(Long robotRecipeId);

    boolean existsByRobotRecipeIdAndTitle(Long robotRecipeId, String title);
}
