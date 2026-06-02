package com.omnikit.recipe.repository;

import com.omnikit.recipe.entity.Waypoint;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface WaypointRepository extends JpaRepository<Waypoint, Long>, JpaSpecificationExecutor<Waypoint> {

    boolean existsBySiteIdAndNameAndDeletedAtIsNull(Long siteId, String name);
}
