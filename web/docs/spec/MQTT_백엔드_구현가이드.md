Omni-Kit 백엔드에 MQTT 통신을 구현하려 한다.
각 단계마다 나와 논의 후 진행해줘. 혼자 끝까지 가지 말고, 단계별로 확인 받을 것.

---

### 작업 경로
- 백엔드: C:\SSAFY\AIot\S14P31S303\web\backend
- MQTT 명세 (SSOT):
  - docs/mqtt_bridge/mqtt_data_reference.md  ← 토픽·페이로드·errorCode
  - docs/mqtt_bridge/backend_handoff.md      ← commandType 매핑·책임 분리
  - docs/mqtt_bridge/web_mqtt_bridge.md      ← QoS·retain·idempotency 정책

---

### 인프라 컨텍스트 (deploy/ 기준)

**Broker**: `eclipse-mosquitto:2`, Docker 서비스명 `mqtt`, 내부포트 `1883`

**환경변수** (`deploy/env/spring.env.example` 기준 — 이미 정의됨):
```
MQTT_BROKER_URL=tcp://mqtt:1883    # 로컬 개발은 tcp://localhost:1883
MQTT_CLIENT_ID=omnikit-backend     # 고정 ID (Blue/Green 중 1개만 활성)
MQTT_USERNAME=                     # 개발환경 anonymous, 운영은 mqtt.env 참조
MQTT_PASSWORD=
```

**application.yml 추가 필요**:
```yaml
mqtt:
  broker-url: ${MQTT_BROKER_URL:tcp://localhost:1883}
  client-id: ${MQTT_CLIENT_ID:omnikit-backend-dev}
  username: ${MQTT_USERNAME:}
  password: ${MQTT_PASSWORD:}
```

---

### 현재 상태 (확인된 사항)
- build.gradle에 의존성 이미 있음:
  - spring-integration-mqtt
  - org.eclipse.paho.client.mqttv3:1.2.5
- Robot 엔티티에 mqtt_topic 컬럼 존재
- MQTT 설정 클래스(MqttConfig) 없음 — 신규 생성 필요
- RobotCommandService: MQTT HOLD, 현재 SIMULATED 디스패치만
- RobotGripperCommandService: 동일
- SimulatorTickWorker: SIM 로봇 전용 (mqtt_topic IS NULL / serial 'SIM-%')
  → 실 로봇 연동 후에도 SIM 로봇에는 그대로 유지

---

### 구현 순서 (각 단계 논의 후 진행)

**Step 1. MqttConfig**
- MqttPahoClientFactory (broker URL, clientId, keepAlive)
- MessageChannel inbound/outbound 선언
- MqttPahoMessageDrivenChannelAdapter (subscribe 토픽 목록)
- 실 로봇 없는 환경에서 연결 실패 시 graceful skip 처리

**Step 2. Envelope 모델**
- MqttEnvelope<T> (messageId, timestamp, correlationId, payload)
- UUID v7 생성 유틸리티
- ObjectMapper 설정 (snake_case, null 무시 등)

**Step 3. MqttPublisher (cmd/* 발행)**
- publish(robotId, cmdTopic, envelope) 공통 메서드
- 재송신 시 messageId 재사용 정책 (dedup용)
- SIM 로봇이면 publish skip (mqtt_topic IS NULL 체크)

**Step 4. evt/* 수신 라우터**
- 토픽 파싱 → robotId 추출
- eventType 기반 핸들러 분기:
  - evt/status → robot_status 업데이트
  - evt/event → JOB_COMPLETED/FAILED, GRIPPER_DONE/FAILED, STEP_* 처리
  - evt/safety → safety 상태 반영
  - evt/freedrive → freedrive 상태 반영
  - system/heartbeat → adapter 생존 추적
- retain=true 토픽 snapshot 처리 (connect 직후 1개 자동 도착 → 이벤트 아닌 snapshot으로)

**Step 5. RobotCommandService 연결**
- commandType → cmd 토픽 매핑:
  - MOVE_HOME → cmd/move {actionType:"HOME"}
  - STOP → cmd/stop {graceful:true}
  - EMERGENCY_STOP → cmd/stop {graceful:false}
  - START → cmd/recover
- 실 로봇이면 MQTT publish, SIM이면 기존 SIMULATED 흐름 유지

**Step 6. RobotGripperCommandService 연결**
- cmd/gripper {width, force} publish
- 실 로봇 / SIM 분기

**Step 7. JobExecutionService 연결 (JOB-006)**
- step 배열 → cmd/run_program payload 변환
  (PICK → source, PLACE → target, HOME → homeName)
- JOB_STARTED / JOB_COMPLETED / JOB_FAILED evt 처리
  → recipe_log UPDATE + robot_status UPDATE + WebSocket broadcast

**Step 8. evt/event 핸들러 완성**
- correlationId → executionId 매핑
- recipe_log 상태 전이
- 30초 STALE timeout 처리 + alerts INSERT

---

### Step 1 전 논의 사항

- broker URL 설정 방식 → 위 application.yml 방식으로 결정 ✅
- clientId 전략 → `omnikit-backend` 고정 ✅
- **연결 실패 시 앱 기동 블로킹 여부** — 로컬 개발환경(broker 없음)에서 graceful skip(경고 로그만) vs 기동 실패 중 어느 쪽으로 할지 먼저 논의하자.
