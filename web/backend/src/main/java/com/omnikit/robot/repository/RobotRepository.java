package com.omnikit.robot.repository;

import com.omnikit.robot.entity.Robot;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import java.util.Optional;

public interface RobotRepository extends JpaRepository<Robot, Long>, JpaSpecificationExecutor<Robot> {

    /**
     * 같은 그룹 내 활성 로봇 이름 충돌 사전 검사 (정책 {@code uq_robot_group_name_active} 부분 인덱스).
     * {@code groupId} 가 NULL 이면 사이트 풀로, 본 검사는 호출 측이 건너뛴다.
     */
    boolean existsByGroupIdAndNameAndDeletedAtIsNullAndRobotIdNot(Long groupId, String name, Long robotId);

    boolean existsByGroupIdAndNameAndDeletedAtIsNull(Long groupId, String name);

    boolean existsBySerialNumberAndDeletedAtIsNull(String serialNumber);

    boolean existsBySerialNumberAndDeletedAtIsNullAndRobotIdNot(String serialNumber, Long robotId);

    boolean existsByRobotModelIdAndDeletedAtIsNull(Long robotModelId);

    /**
     * 활성 로봇 mqtt_topic 충돌 사전 검사 (부분 인덱스 {@code uq_robot_mqtt_topic_active}).
     * SIM 로봇은 mqtt_topic IS NULL 이라 호출 측이 null/blank 일 때 검사를 건너뛴다.
     */
    boolean existsByMqttTopicAndDeletedAtIsNull(String mqttTopic);

    boolean existsByMqttTopicAndDeletedAtIsNullAndRobotIdNot(String mqttTopic, Long robotId);

    /** evt/* 수신 시 mqttTopic 으로 로봇 조회 — soft-delete 제외. */
    Optional<Robot> findByMqttTopicAndDeletedAtIsNull(String mqttTopic);
}
