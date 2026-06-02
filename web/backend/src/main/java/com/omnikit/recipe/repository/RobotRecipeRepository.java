package com.omnikit.recipe.repository;

import com.omnikit.recipe.entity.RobotRecipe;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface RobotRecipeRepository extends JpaRepository<RobotRecipe, Long>, JpaSpecificationExecutor<RobotRecipe> {

    java.util.Optional<RobotRecipe> findByRobotIdAndRecipeId(Long robotId, Long recipeId);
}
