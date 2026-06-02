package com.omnikit.config;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.context.event.ApplicationStartedEvent;
import org.springframework.context.event.EventListener;
import org.springframework.integration.mqtt.inbound.MqttPahoMessageDrivenChannelAdapter;
import org.springframework.integration.mqtt.outbound.MqttPahoMessageHandler;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * MQTT 어댑터 지연 기동 및 graceful skip 처리.
 *
 * <p>ApplicationStartedEvent (컨텍스트 완전 초기화 후) 수신 시 start 를 시도.
 * TCP 사전 체크로 브로커 도달 불가 시 {@code adapter.start()} 자체를 건너뜀
 * → 어댑터가 RUNNING 상태가 되지 않아 shutdown 시 spurious ERROR 로그 방지.
 *
 * <p>Paho v3 주의: automaticReconnect=false 이므로 연결 성공 후 끊긴 경우도
 * 아래 @Scheduled 폴러가 재연결을 담당한다.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class MqttLifecycleManager {

    private final MqttPahoMessageDrivenChannelAdapter mqttInboundAdapter;
    private final MqttPahoMessageHandler mqttOutboundHandler;
    private final MqttProperties mqttProperties;

    private volatile boolean mqttConnected = false;

    @EventListener(ApplicationStartedEvent.class)
    public void onApplicationStarted() {
        tryConnect();
    }

    // initialDelay: ApplicationStartedEvent 와 동시 실행(race) 방지.
    // 10s 주기: Blue/Green 롤백 시 활성 색 전환을 ~10s 내 반영 (옛 활성 stop → 새 활성 start).
    @Scheduled(fixedDelay = 10_000, initialDelay = 10_000)
    public void reconcile() {
        tryConnect();
    }

    private synchronized void tryConnect() {
        boolean active = isActiveContainer();

        // 비활성 색 컨테이너는 MQTT 에 붙으면 안 됨 — 같은 client ID 로 활성 컨테이너를
        // session takeover 시켜 무한 reconnect 폭풍을 유발하므로, 떠 있으면 내려놓는다.
        if (!active) {
            if (mqttInboundAdapter.isRunning() || mqttOutboundHandler.isRunning()) {
                stopAdapters();
                log.info("MQTT adapters stopped — this container is standby (active-color != {}).",
                        mqttProperties.appColor());
            }
            return;
        }

        if (mqttInboundAdapter.isRunning()) {
            mqttConnected = true;
            return;
        }

        if (!isBrokerReachable()) {
            log.warn("MQTT broker unreachable ({}) — MQTT features disabled. Retry in 10s.",
                    mqttProperties.brokerUrl());
            return;
        }

        try {
            mqttInboundAdapter.start();
            mqttOutboundHandler.start();
            mqttConnected = true;
            log.info("MQTT adapters started — subscribed to evt/+ and system/heartbeat");
        } catch (Exception e) {
            mqttConnected = false;
            log.warn("MQTT adapter start failed — MQTT features disabled. Retry in 10s. Cause: {}",
                    e.getMessage());
        }
    }

    private void stopAdapters() {
        try {
            mqttInboundAdapter.stop();
        } catch (Exception ignored) {
            // 미기동 상태였을 수 있음 — 정리할 리소스 없음
        }
        try {
            mqttOutboundHandler.stop();
        } catch (Exception ignored) {
            // 동일
        }
        mqttConnected = false;
    }

    /**
     * 이 컨테이너가 MQTT 를 소유해야 하는 활성 색인지 판정.
     *
     * <ul>
     *   <li>app-color 미설정(로컬/테스트): 단일 인스턴스 → 항상 활성</li>
     *   <li>app-color 설정: 활성색 파일을 읽어 일치 시 활성</li>
     *   <li>파일 부재/읽기 실패: <b>비활성으로 간주(fail-safe)</b> — 충돌 방지가 최우선이라
     *       활성임을 증명 못 하면 공유 client ID 를 잡지 않는다</li>
     * </ul>
     */
    private boolean isActiveContainer() {
        String myColor = mqttProperties.appColor();
        if (myColor == null || myColor.isBlank()) {
            return true; // 단일 인스턴스 (로컬/dev/test)
        }
        try {
            String active = Files.readString(Path.of(mqttProperties.activeColorFile())).trim();
            return myColor.equalsIgnoreCase(active);
        } catch (Exception e) {
            log.warn("active-color 파일 읽기 실패({}) — standby 로 간주(MQTT 비연결). Cause: {}",
                    mqttProperties.activeColorFile(), e.getMessage());
            return false;
        }
    }

    /**
     * 브로커 URL(tcp://host:port)에 TCP 소켓 연결을 2초 타임아웃으로 시도.
     * adapter.start() 전에 호출하여 unreachable 시 어댑터를 RUNNING 상태로 만들지 않는다.
     */
    private boolean isBrokerReachable() {
        try {
            String url = mqttProperties.brokerUrl().replaceFirst("^tcp://", "");
            int lastColon = url.lastIndexOf(':');
            String host = url.substring(0, lastColon);
            int port = Integer.parseInt(url.substring(lastColon + 1));
            try (Socket socket = new Socket()) {
                socket.connect(new InetSocketAddress(host, port), 2_000);
                return true;
            }
        } catch (Exception e) {
            return false;
        }
    }

    /** Step 3 MqttPublisher 및 Step 8 health check 에서 참조 */
    public boolean isMqttConnected() {
        return mqttConnected;
    }
}
