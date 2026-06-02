package com.omnikit.mqtt;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.config.MqttLifecycleManager;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.integration.mqtt.outbound.MqttPahoMessageHandler;
import org.springframework.integration.mqtt.support.MqttHeaders;
import org.springframework.messaging.support.MessageBuilder;
import org.springframework.stereotype.Component;

/**
 * MQTT cmd/* 발행 공통 컴포넌트.
 *
 * <p>규칙:
 * <ul>
 *   <li>cmdTopic == null → SIM 로봇 (Robot.mqttTopic IS NULL): publish 완전 skip.
 *   <li>MQTT 미연결 상태 → WARN 로그 후 discard.
 *   <li>재송신 시 동일 envelope(messageId 불변) 전달 → Paho LRU dedup 캐시 적중.
 * </ul>
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class MqttPublisher {

    private final MqttPahoMessageHandler mqttOutboundHandler;
    private final MqttLifecycleManager mqttLifecycleManager;
    private final ObjectMapper objectMapper;

    /**
     * MQTT cmd/* 토픽으로 envelope를 발행한다.
     *
     * @param robotId  로봇 ID (로그용)
     * @param cmdTopic 발행 토픽 — {@code null}이면 SIM 로봇으로 판단하여 skip
     * @param envelope 발행 페이로드 (재송신 시 동일 인스턴스 재사용)
     */
    public void publish(String robotId, String cmdTopic, MqttEnvelope<?> envelope) {
        if (cmdTopic == null) {
            log.debug("Robot {} mqtt_topic IS NULL (simulated) — publish skipped", robotId);
            return;
        }
        if (!mqttLifecycleManager.isMqttConnected()) {
            log.warn("MQTT not connected — discarding cmd to robot {} topic={}", robotId, cmdTopic);
            return;
        }
        try {
            String json = objectMapper.writeValueAsString(envelope);
            mqttOutboundHandler.handleMessage(
                    MessageBuilder.withPayload(json)
                            .setHeader(MqttHeaders.TOPIC, cmdTopic)
                            .setHeader(MqttHeaders.QOS, 1)
                            .setHeader(MqttHeaders.RETAINED, false)
                            .build());
            log.debug("MQTT cmd published — topic={} messageId={}", cmdTopic, envelope.messageId());
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("MQTT payload serialization failed: " + cmdTopic, e);
        }
    }
}
