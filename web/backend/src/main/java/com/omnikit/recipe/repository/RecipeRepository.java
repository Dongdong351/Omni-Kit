package com.omnikit.recipe.repository;

import com.omnikit.recipe.entity.Recipe;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface RecipeRepository extends JpaRepository<Recipe, Long>, JpaSpecificationExecutor<Recipe> {

    boolean existsBySiteIdAndName(Long siteId, String name);

    boolean existsBySiteIdAndNameAndRecipeIdNot(Long siteId, String name, Long recipeId);
}
