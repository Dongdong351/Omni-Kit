package com.omnikit.mqtt;

import com.omnikit.config.MqttConfig;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.integration.annotation.ServiceActivator;
import org.springframework.integration.mqtt.support.MqttHeaders;
import org.springframework.messaging.Message;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;

/**
 * MQTT inbound 라우터.
 *
 * <p>mqttInboundChannel 에 도착한 메시지를 토픽으로 분기해 MqttEvtService 에 위임한다.
 *
 * <p>토픽 구조: {@code omnikit/{mqttTopicSegment}/evt/{type}} 또는 {@code omnikit/system/heartbeat}.
 * retain=true 플래그를 핸들러에 전달 — evt/event 는 retained 수신 시 skip.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class MqttEvtRouter {

    private final MqttEvtService evtService;

    @ServiceActivator(inputChannel = MqttConfig.MQTT_INBOUND_CHANNEL)
    public void route(Message<?> message) {
        String topic = (String) message.getHeaders().get(MqttHeaders.RECEIVED_TOPIC);
        boolean retained = Boolean.TRUE.equals(message.getHeaders().get(MqttHeaders.RECEIVED_RETAINED));
        String json = extractJson(message);
        if (json == null) return;

        // omnikit/system/heartbeat
        if (MqttConfig.TOPIC_SYS_HEARTBEAT.equals(topic)) {
            evtService.handleHeartbeat(json);
            return;
        }

        // omnikit/{segment}/evt/{type}
        String[] parts = topic != null ? topic.split("/") : new String[0];
        if (parts.length != 4 || !"omnikit".equals(parts[0]) || !"evt".equals(parts[2])) {
            log.warn("Unrecognized MQTT topic: {}", topic);
            return;
        }

        String mqttTopicBase = parts[0] + "/" + parts[1]; // e.g. "omnikit/ur5_main"
        String evtType = parts[3];

        try {
            switch (evtType) {
                case "status"    -> evtService.handleStatus(mqttTopicBase, json, retained);
                case "event"     -> evtService.handleEvent(mqttTopicBase, json, retained);
                case "safety"    -> evtService.handleSafety(mqttTopicBase, json, retained);
                case "freedrive" -> evtService.handleFreeDrive(mqttTopicBase, json, retained);
                case "conversation" -> evtService.handleConversation(mqttTopicBase, json, retained);
                default -> log.warn("Unknown evt type '{}' on topic {}", evtType, topic);
            }
        } catch (Exception e) {
            log.error("MQTT evt processing error — topic={}: {}", topic, e.getMessage(), e);
        }
    }

    private static String extractJson(Message<?> message) {
        Object payload = message.getPayload();
        if (payload instanceof String s) return s;
        if (payload instanceof byte[] bytes) return new String(bytes, StandardCharsets.UTF_8);
        log.warn("Unexpected MQTT payload type: {}", payload.getClass().getSimpleName());
        return null;
    }
}
