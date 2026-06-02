package com.omnikit.robot.repository;

import com.omnikit.robot.entity.RobotStatus;
import org.springframework.data.jpa.repository.JpaRepository;

public interface RobotStatusRepository extends JpaRepository<RobotStatus, Long> {
}
