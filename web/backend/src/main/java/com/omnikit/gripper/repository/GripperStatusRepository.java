package com.omnikit.gripper.repository;

import com.omnikit.gripper.entity.GripperStatus;
import org.springframework.data.jpa.repository.JpaRepository;

public interface GripperStatusRepository extends JpaRepository<GripperStatus, Long> {
}
