package com.omnikit.config;

import lombok.extern.slf4j.Slf4j;
import org.eclipse.paho.client.mqttv3.MqttConnectOptions;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.integration.channel.DirectChannel;
import org.springframework.integration.mqtt.core.DefaultMqttPahoClientFactory;
import org.springframework.integration.mqtt.inbound.MqttPahoMessageDrivenChannelAdapter;
import org.springframework.integration.mqtt.outbound.MqttPahoMessageHandler;
import org.springframework.messaging.MessageChannel;

@Configuration
@EnableConfigurationProperties(MqttProperties.class)
@Slf4j
public class MqttConfig {

    // 토픽 상수 — Step 4 evt 라우터에서 재사용
    public static final String TOPIC_EVT_WILDCARD  = "omnikit/+/evt/+";
    public static final String TOPIC_SYS_HEARTBEAT = "omnikit/system/heartbeat";

    // 채널 Bean 이름 상수 — Step 3 MqttPublisher, Step 4 라우터에서 @Qualifier로 참조
    public static final String MQTT_INBOUND_CHANNEL  = "mqttInboundChannel";
    public static final String MQTT_OUTBOUND_CHANNEL = "mqttOutboundChannel";

    @Bean
    public DefaultMqttPahoClientFactory mqttClientFactory(MqttProperties props) {
        MqttConnectOptions options = new MqttConnectOptions();
        options.setServerURIs(new String[]{props.brokerUrl()});
        options.setKeepAliveInterval(60);
        options.setConnectionTimeout(5);
        options.setCleanSession(true);
        options.setAutomaticReconnect(false);

        if (props.username() != null && !props.username().isBlank()) {
            options.setUserName(props.username());
            options.setPassword(props.password() != null
                    ? props.password().toCharArray() : new char[0]);
        }

        DefaultMqttPahoClientFactory factory = new DefaultMqttPahoClientFactory();
        factory.setConnectionOptions(options);
        return factory;
    }

    /** cmd/* 발행 채널 — Step 3 MqttPublisher 가 메시지를 write */
    @Bean(MQTT_OUTBOUND_CHANNEL)
    public MessageChannel mqttOutboundChannel() {
        return new DirectChannel();
    }

    /** evt/* 수신 채널 — Step 4 라우터가 subscribe */
    @Bean(MQTT_INBOUND_CHANNEL)
    public MessageChannel mqttInboundChannel() {
        return new DirectChannel();
    }

    /**
     * MQTT 인바운드 어댑터 (구독: evt/+, system/heartbeat).
     *
     * <p>setAutoStartup(false) — 브로커 없는 환경에서 컨텍스트 초기화 블로킹 방지.
     * 실제 start 는 {@link MqttLifecycleManager} 가 TCP 도달 가능 여부를 확인한 후 시도.
     *
     * <p>QoS 배열은 토픽 배열 순서와 1:1 대응:
     * <ul>
     *   <li>omnikit/+/evt/+ → QoS 1 (at-least-once, 모든 evt 서브타입 통일)
     *   <li>omnikit/system/heartbeat → QoS 0 (best-effort, 1Hz fire-and-forget)
     * </ul>
     */
    @Bean
    public MqttPahoMessageDrivenChannelAdapter mqttInboundAdapter(
            DefaultMqttPahoClientFactory factory,
            MqttProperties props,
            @Qualifier(MQTT_INBOUND_CHANNEL) MessageChannel inboundChannel) {

        // destroy() 오버라이드: 어댑터가 한 번도 start() 되지 않은 경우(broker 미연결)
        // 내부 client==null 상태에서 super.destroy()가 NPE를 던지므로 흡수
        MqttPahoMessageDrivenChannelAdapter adapter =
                new MqttPahoMessageDrivenChannelAdapter(
                        props.clientId() + "-inbound",
                        factory,
                        TOPIC_EVT_WILDCARD,
                        TOPIC_SYS_HEARTBEAT) {
                    @Override
                    public void destroy() {
                        try {
                            super.destroy();
                        } catch (Exception ignored) {
                            // client==null: 연결된 적 없으므로 정리할 리소스 없음
                        }
                    }
                };

        adapter.setQos(new int[]{1, 0});
        adapter.setOutputChannel(inboundChannel);
        adapter.setAutoStartup(false);
        return adapter;
    }

    /**
     * MQTT 아웃바운드 핸들러 — MqttPublisher 가 직접 주입받아 handleMessage() 호출.
     *
     * <p>@ServiceActivator 미사용: Spring Integration 이 자동 기동하지 않으므로
     * 브로커 없는 환경에서 컨텍스트 초기화 블로킹 없음.
     * 실제 start/connect 는 {@link MqttLifecycleManager} 가 TCP 확인 후 시도.
     */
    @Bean
    public MqttPahoMessageHandler mqttOutboundHandler(
            DefaultMqttPahoClientFactory factory, MqttProperties props) {
        MqttPahoMessageHandler handler = new MqttPahoMessageHandler(
                props.clientId() + "-outbound", factory);
        handler.setAsync(true);
        handler.setDefaultQos(1);
        handler.setDefaultRetained(false);
        return handler;
    }
}
