package com.omnikit.robot.repository;

import com.omnikit.robot.entity.RobotModel;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

public interface RobotModelRepository extends JpaRepository<RobotModel, Long>, JpaSpecificationExecutor<RobotModel> {

    /** 활성 (manufacturer, modelName) 중복 사전 검사 ({@code uq_robot_model_name_active} 부분 인덱스 대응). */
    boolean existsByManufacturerAndModelNameAndDeletedAtIsNull(String manufacturer, String modelName);

    boolean existsByManufacturerAndModelNameAndDeletedAtIsNullAndRobotModelIdNot(
            String manufacturer, String modelName, Long robotModelId);
}
