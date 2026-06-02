package com.omnikit.gripper.repository;

import com.omnikit.gripper.entity.GripperModel;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface GripperModelRepository extends JpaRepository<GripperModel, Long>, JpaSpecificationExecutor<GripperModel> {

    boolean existsByManufacturerAndModelNameAndDeletedAtIsNull(String manufacturer, String modelName);

    boolean existsByManufacturerAndModelNameAndDeletedAtIsNullAndGripperModelIdNot(
            String manufacturer, String modelName, Long gripperModelId);
}
