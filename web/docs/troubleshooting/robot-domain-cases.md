# Omni-Kit 로봇 도메인 트러블슈팅 사례집

> 작성일: 2026-05-04
> 대상 도메인: 로봇 제어 (ROBOT-001~017), Free Drive (수동 가이드 모드), MQTT 통신
> 스택: Spring Boot 3.5 / Java 21 / PostgreSQL / Redis / Mosquitto / React 19 + TanStack Query

---

## 사례 1. 권한 검증 사일런트 누락 — 중복 코드가 가려낸 보안 버그

### 배경
Omni-Kit는 사이트(공장) → 그룹(작업 라인) → 사용자 → 로봇의 다층 소유 구조다.
역할별 데이터 접근 범위는 다음과 같이 다르다.

| 역할 | 접근 범위 |
|------|---------|
| admin | 사이트 전체 로봇 |
| manager | 사이트 + 본인 그룹의 로봇 |
| worker | 본인이 연결한 로봇만 |

모든 조회·제어 API는 호출자 역할에 따라 SQL `WHERE` 절을 다르게 부여해야 한다.
처음에는 각 서비스(`RobotService`, `FreeDriveService`)에 scope 분기 코드를 그대로 복사해서 사용하고 있었다.

### 문제 인식
코드 리뷰 도중 두 가지가 겹쳐 발견되었다.

1. **중복**: `RobotService` 와 `FreeDriveService` 에 `loadOperatorMembership()` + scope 빌더 코드가 거의 동일하게 따로 존재.
2. **누락**: `RobotService.filterAccessibleRobots()` 의 worker 분기에 WHERE 필터가 빠져 있음.

```java
// 발견 당시 코드 (요약)
switch (siteRole) {
    case "admin"   -> where.append(" AND r.site_id = ?");
    case "manager" -> where.append(" AND r.site_id = ? AND r.group_id = ?");
    default        -> { /* worker — 필터 없음 */ }
}
```

조회 메서드(`list`, `getDetail`)에서는 worker 분기에 `AND r.user_id = ?` 가 정상적으로 들어가 있었지만,
배치 명령 사전 필터링용으로 쓰는 `filterAccessibleRobots()` 에서는 default case가 비어 있었다.

### 영향 범위
- ROBOT-012 (배치 명령), ROBOT-013 (배치 정지) 처리 흐름에서 worker가 임의의 robotId 목록을 보냈을 때 권한 우회 가능성.
- 실제 권한 검증은 명령 처리 단계에서 한 번 더 수행되어 silent escalation으로 이어지지는 않았으나, 코드 경로상 노출 상태였다.

### 해결 — 분기 정책을 타입 시스템에 강제

#### 1) 공통 컴포넌트 추출
`OperatorScopeResolver` 를 새로 만들어 두 서비스가 공유하도록 했다.

#### 2) WorkerScope enum 도입
worker 분기는 호출 맥락에 따라 동작이 달라야 한다 — 이를 enum으로 강제했다.

```java
public enum WorkerScope {
    OWN_ROBOTS,    // AND user_id = ?           — 조회용 (자기 로봇만)
    REJECT,        // throw FORBIDDEN AUTH_009  — 단일 명령용 (권한 없으면 거부)
    EMPTY_RESULT,  // AND false                 — 배치 사전 필터링용 (안전한 0건)
}
```

#### 3) 호출처에서 명시적 선택 강제
모든 호출이 enum을 명시적으로 전달해야 한다. default 케이스를 두지 않아 새 enum 추가 시 컴파일러가 미처리 case를 잡아준다.

```java
// 배치 명령 사전 필터 — worker가 권한 밖 로봇 ID를 섞어 보내도 결과는 빈 집합
scopeResolver.appendScope(where, args, ms, userId, "", WorkerScope.EMPTY_RESULT);

// 단일 정지 명령 — worker는 권한 밖이면 즉시 403
scopeResolver.appendScope(where, args, ms, userId, "", WorkerScope.REJECT);

// 일반 조회 — worker는 자기 로봇만
scopeResolver.appendScope(where, args, ms, userId, "r.", WorkerScope.OWN_ROBOTS);
```

### 학습
- **중복은 단순한 코드 위생 문제가 아니라 보안 버그를 숨기는 가장 효과적인 방법**이다. 두 곳에 같은 SQL을 쓰면 한쪽만 패치하기 쉽다.
- 정책 분기는 `default` 회피 + enum으로 모델링해 컴파일러에게 case 강제 책임을 떠넘긴다.
- 리팩토링의 목표는 "기능 동일 보장"보다 "각 분기가 무엇이 달랐는지 명시화"여야 한다.

### 관련 파일
- `web/backend/src/main/java/com/omnikit/common/security/OperatorScopeResolver.java` (신규)
- `web/backend/src/main/java/com/omnikit/domain/robot/service/RobotService.java`
- `web/backend/src/main/java/com/omnikit/domain/robot/service/FreeDriveService.java`

---

## 사례 2. 단방향 MQTT — 데모는 통과, 통합 테스트에서 들통난 인프라 결손

### 배경
Spring Boot 백엔드는 MQTT broker를 통해 로봇과 통신한다.
명령 발행은 다음과 같이 구현되어 있었다.

| API | 토픽 |
|-----|------|
| ROBOT-004 (제어) | `robots/{robotId}/commands` |
| ROBOT-005 (그리퍼) | `robots/{robotId}/gripper/commands` |
| ROBOT-006/013 (정지) | `robots/{robotId}/stop` |
| ROBOT-015/016 (Free Drive) | `robots/{robotId}/free-drive` |

로봇 상태는 `robot_current_status` 테이블 row를 ROBOT-003 endpoint로 조회하는 구조.

### 문제 인식
실 로봇 연동 테스트 우선순위 검토 중 `MqttConfig` 를 점검하면서 발견했다.

```java
// 발견 당시 — subscriber adapter
return new MqttPahoMessageDrivenChannelAdapter(
        clientId + "-sub",
        factory,
        "test/#"   // 개발 디버깅용 토픽만 구독
);

// 핸들러는 로그만 출력
return message -> {
    log.info("MQTT received [topic={}]: {}", topic, message.getPayload());
};
```

즉, 백엔드는 publish만 하고 로봇이 보내는 텔레메트리(상태/관절각/그리퍼)를 받는 코드가 한 줄도 없었다.
ROBOT-014 (시뮬 등록) 시점에 박힌 초기값이 `robot_current_status` 에 영구히 남아 있었다.

### 영향
- ROBOT-003 status API가 영원히 등록 시점 데이터 반환.
- 프론트가 polling 해도 같은 값 → "로봇이 죽은 것처럼 보임".
- `mqtt_status` 컬럼은 등록 시점에 한 번만 박혀 런타임 연결 상태 미반영.

### 해결 — 토픽 패턴 라우터 + 도메인별 listener

#### 토픽 스키마 정의 (upstream — 로봇 → 백엔드)

| 토픽 | 페이로드 | 처리 |
|------|---------|------|
| `robots/{id}/state` | `{ robotStatus, gripperStatus, pose, joints, system }` | `robot_current_status` COALESCE UPDATE |
| `robots/{id}/connection` | `{ status: "ONLINE" \| "OFFLINE" }` (LWT) | `mqtt_status` 갱신 |
| `robots/{id}/command/ack` | `{ commandId, result, message }` | 로깅 (1차 MVP) |

#### 핵심 설계 결정

**1) 토픽 패턴 정규식 + UUID 검증**

broker에서 들어온 메시지는 외부 신뢰 영역으로 간주한다. 토픽 자체를 정규식으로 검증하고 robotId가 UUID 포맷이 아니면 거부.

```java
private static final Pattern STATE_TOPIC =
    Pattern.compile("^robots/([0-9a-fA-F-]{36})/state$");

public void route(String topic, String payload) {
    Matcher m;
    if ((m = STATE_TOPIC.matcher(topic)).matches()) {
        UUID robotId = parseUuid(m.group(1));
        if (robotId != null) telemetryListener.onState(robotId, payload);
    }
    // ... 나머지 토픽 분기
}
```

**2) 부분 업데이트를 위한 COALESCE**

로봇이 일부 필드만 보내도 기존 값이 보존되어야 한다 (예: 그리퍼 없는 모델은 `gripperStatus` 안 보냄).

```sql
UPDATE robot_current_status SET
    robot_status   = COALESCE(?, robot_status),
    gripper_status = COALESCE(?, gripper_status),
    current_pos_x  = COALESCE(?, current_pos_x),
    ...
    updated_at     = now()
WHERE robot_id = ?
```

**3) SIMULATED 가드 — 시뮬 로봇 보호**

connectivity 토픽은 실 로봇에서만 발행된다. 실수로 SIMULATED 로봇의 `mqtt_status='SIMULATED'` 를 덮어쓰지 않도록 WHERE에서 가드.

```sql
UPDATE robot_current_status
   SET mqtt_status = ?, updated_at = now()
 WHERE robot_id = ? AND mqtt_status <> 'SIMULATED'
```

**4) 미등록 robotId 자동 무시**

별도 EXISTS 체크 없이 `UPDATE` 가 0 row affected로 자연스럽게 무시되도록 설계 (방어적이면서 코드는 단순).

```java
int updated = jdbcTemplate.update(...);
if (updated == 0) log.debug("telemetry for unknown robot ignored robotId={}", robotId);
```

### 학습
- **단방향 인프라는 단위 테스트와 데모를 통과해도 통합 테스트 시점에 반드시 들통난다.**
- 외부 시스템과의 양방향 통신은 publisher 작성 시점에 subscriber도 같이 설계해야 한다 (분리하면 잊는다).
- broker는 외부 신뢰 경계 — 정규식 + UUID 파싱으로 신뢰 경계를 명확히.
- 도메인 코드와 인프라 코드를 분리하기 위해 `MqttConfig` 는 도메인 라우터 인터페이스만 의존하고, 라우터(`RobotMqttRouter`) 가 구체 listener에 위임하는 구조로 설계.

### 관련 파일
- `web/backend/src/main/java/com/omnikit/config/MqttConfig.java` (구독 토픽 다중화)
- `web/backend/src/main/java/com/omnikit/domain/robot/mqtt/RobotMqttRouter.java` (신규)
- `web/backend/src/main/java/com/omnikit/domain/robot/mqtt/RobotTelemetryListener.java` (신규)
- `web/backend/src/main/java/com/omnikit/domain/robot/mqtt/RobotConnectionListener.java` (신규)
- `web/backend/src/main/java/com/omnikit/domain/robot/mqtt/RobotCommandAckListener.java` (신규)

---

## 사례 3. 운영 안전 — Free Drive 무인 방치 차단을 위한 다층 방어

### 배경
**Free Drive** 는 로봇팔 모터를 컴플라이언스(저저항) 모드로 전환해 작업자가 손으로 직접 자세를 잡을 수 있게 하는 모드다.

위험 특성:
- 활성 중에는 모터 락이 풀려 약한 외력에도 로봇팔이 움직임.
- 작업자가 자리를 비운 사이 외력(진동, 충돌)에 반응하면 충돌·낙하 위험.
- 일정 시간 후 자동 해제되어야 하며, 이상 상황에서는 즉시 강제 해제되어야 한다.

### 문제 시나리오
1. 작업자가 Free Drive 활성 (예: timeout 300초).
2. 활성 후 로봇 PC가 네트워크에서 끊김 (LAN 케이블 빠짐, Wi-Fi 단절 등).
3. 백엔드는 끊김을 감지하지 못함 → `free_drive_active=true` 그대로 유지.
4. 로봇 측은 백엔드의 disable 명령을 받지 못한 채 컴플라이언스 모드 유지.
5. 작업자가 자리를 비우면 로봇팔이 무인 방치 상태로 외력에 반응.

### 다층 방어 설계
single point of failure를 피하기 위해 세 개의 독립적 메커니즘을 설계.

#### 1차 방어 — MQTT LWT 기반 즉시 감지
- 로봇 측 MQTT 클라이언트가 connect 시 LWT(Last Will and Testament)를 `robots/{id}/connection` 에 OFFLINE 페이로드로 등록.
- broker가 연결 끊김을 감지하면 LWT 즉시 발행.
- `RobotConnectionListener` 가 OFFLINE 수신 → `free_drive_active` 체크 → `autoDisable` 호출.

```java
if ("DISCONNECTED".equals(mqttStatus) && updated > 0) {
    forceDisableFreeDriveIfActive(robotId);
}

private void forceDisableFreeDriveIfActive(UUID robotId) {
    UUID startedBy = jdbcTemplate.queryForObject(...);
    if (startedBy == null) return;
    freeDriveService.autoDisable(robotId, startedBy,
            "DISCONNECTED", "MQTT 연결 끊김으로 자동 해제");
    log.warn("free_drive force-disabled (DISCONNECTED) robotId={}", robotId);
}
```

#### 2차 방어 — `@Scheduled` 폴링 워커
LWT를 못 받는 케이스(broker 자체 다운, 로봇 측 LWT 미등록 등)를 백업.

```java
@Scheduled(fixedDelay = 5_000)
public void sweep() {
    List<ExpiredRow> expired = jdbcTemplate.query("""
        SELECT rcs.robot_id, rcs.free_drive_started_by, r.connection_mode
          FROM robot_current_status rcs
          JOIN robots r ON r.id = rcs.robot_id
         WHERE rcs.free_drive_active = true
           AND rcs.free_drive_expires_at < now()
         LIMIT 50
    """, ...);

    for (ExpiredRow row : expired) {
        freeDriveService.autoDisable(row.robotId(), row.startedBy(),
                "TIMEOUT", "자동 해제 (시간 만료)");
        if (row.connectionMode() == ConnectionMode.REAL) {
            mqttPublisher.publishFreeDriveDisable(...);
        }
    }
}
```

#### 3차 방어 — 사용자 수동 disable
ROBOT-016 endpoint. 시작자 본인 또는 admin/manager 권한.

### 멱등성 보장
다층 방어에서 가장 중요한 것은 동시 발화 안전. `FreeDriveService.autoDisable()` 은 이미 비활성이면 no-op.

```java
public void autoDisable(UUID robotId, UUID actorUserId, String endReason, String reason) {
    FreeDriveStatus statusRow = loadStatusRow(robotId);
    if (statusRow == null || !statusRow.active()) {
        return; // 이미 비활성 — no-op (idempotent)
    }
    // ... 실제 disable 로직
}
```

이 멱등성 덕분에:
- 1·2차가 동시에 실행돼도 중복 처리 없음.
- 워커 인스턴스 다중 배포(스케일 아웃) 시에도 안전.
- broker 재연결로 LWT 메시지 중복 도착해도 안전.

### 학습
- 안전 기능은 단일 메커니즘에 의존하지 말 것 — 즉시 감지(LWT) + 백업 폴링(워커) + 수동 종료(API)의 다층 방어.
- 멱등성을 인터페이스 레벨에서 보장하면 다층 방어를 자유롭게 추가 가능.
- 시스템 장애(네트워크/broker)는 "발생 가능성"이 아니라 "언제 발생할 것인가"의 문제로 모델링.

### 관련 파일
- `web/backend/src/main/java/com/omnikit/domain/robot/mqtt/RobotConnectionListener.java` (LWT 처리)
- `web/backend/src/main/java/com/omnikit/domain/robot/worker/FreeDriveAutoDisableWorker.java` (폴링)
- `web/backend/src/main/java/com/omnikit/domain/robot/service/FreeDriveService.java` (autoDisable 멱등성)

---

## 사례 4. API 계약 검증 자동화 부재 — 6가지 백-프론트 불일치

### 배경
- 백엔드 Spring DTO와 프론트 TypeScript 타입은 별도로 작성됨.
- OpenAPI 자동 생성 도구 미도입.
- API spec 문서는 `web/docs/spec/API명세서.md` 로 수기 관리.

### 발견 경로
프론트 페이지(WS-002, WS-003) 작성 후 백엔드와의 contract 검증 단계에서 DTO/Controller를 직접 읽으며 매핑을 점검.

### 발견된 불일치 6건

| # | 항목 | 잘못된 프론트 구현 | 실제 백엔드 사양 | 영향 |
|---|------|-----------------|----------------|------|
| 1 | Free Drive status 경로 | `GET /free-drive/status` | `GET /free-drive` | 404 |
| 2 | enable 요청 confirmText | 미전송 | `"ENABLE_FREE_DRIVE"` (`@NotBlank`) | 400 검증 실패 |
| 3 | enable 기본 timeout | 120초 | 300초 (백엔드 default) | 의도와 다른 자동 해제 시간 |
| 4 | 시뮬 등록 userId | 사용자 입력 필드 | 인증 토큰에서 추출 | 권한 모델 위반 |
| 5 | LinkResponse 필드 | `createdAt` 사용, 5개 필드 누락 | `linkedAt` + 5개 추가 필드 | 화면 표시 누락 |
| 6 | RegisterMasterRequest | 존재하지 않는 `notes` 필드 | `name`, `connectionMode` 누락 | 등록 실패 |

### 해결
프론트 타입과 API 클라이언트를 백엔드 DTO 기준으로 전부 재작성. 변경을 단일 커밋으로 묶어 각 항목별 의도와 근거를 보존.

### 학습
- **명세서 기반 수작업 매핑은 반드시 어긋난다** — 6건이 발견됐다는 건 실제로는 더 있다는 뜻.
- 다음 단계로 OpenAPI generator (`springdoc-openapi` + `openapi-typescript`) 또는 DTO 코드 생성 도구 도입 검토.
- 프론트 타입을 작성할 때 추측하지 말고 백엔드 DTO를 직접 보면서 한 줄씩 매핑하는 것이 가장 안전.

### 관련 파일
- `web/frontend/src/features/robots/types/robot.ts`
- `web/frontend/src/features/robots/api/robotApi.ts`
- 비교 대상: `web/backend/src/main/java/com/omnikit/domain/robot/dto/*.java`

---

## 회고 — 이 작업의 공통 학습

1. **중복은 보안 버그의 매개체**다. 공통 컴포넌트 추출은 위생이 아니라 안전 문제.
2. **단방향 통신 구조는 다음 단계에서 반드시 막힌다**. publisher 작성 시 subscriber도 동시 설계.
3. **안전 기능은 다층 방어로**, 멱등성으로 다층의 충돌을 흡수.
4. **명세 기반 수작업 매핑은 자동 검증으로 대체**해야 함 — 사람의 주의력은 신뢰할 수 없음.

각 사례는 코드 1~수십 줄의 변경이지만, 발견하기까지의 추론 흐름과 해결 방향의 의사결정이 핵심이다.
