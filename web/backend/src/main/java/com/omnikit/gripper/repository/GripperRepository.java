package com.omnikit.gripper.repository;

import com.omnikit.gripper.entity.Gripper;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface GripperRepository extends JpaRepository<Gripper, Long>, JpaSpecificationExecutor<Gripper> {

    /** 활성 시리얼 글로벌 UNIQUE ({@code uq_gripper_serial_active}). */
    boolean existsBySerialNumberAndDeletedAtIsNull(String serialNumber);

    boolean existsBySerialNumberAndDeletedAtIsNullAndGripperIdNot(String serialNumber, Long gripperId);

    boolean existsByGripperModelIdAndDeletedAtIsNull(Long gripperModelId);
}
