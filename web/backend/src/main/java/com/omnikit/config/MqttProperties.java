package com.omnikit.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "mqtt")
public record MqttProperties(
        String brokerUrl,
        String clientId,
        String username,
        String password,
        /** 이 컨테이너의 Blue/Green 색 (APP_COLOR). 비어있으면 단일 인스턴스로 간주. */
        String appColor,
        /** 현재 활성 색이 기록된 파일 경로 (deploy.sh 가 기록, 컨테이너에 RO 마운트). */
        String activeColorFile) {
}
