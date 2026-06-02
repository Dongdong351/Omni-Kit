# ROS2 통신 3종 정리 — Topic, Service, Action

ROS2의 통신 primitive 3가지를 데이터 흐름·내부 메커니즘·언제 쓸지 관점에서 비교.

## 한 눈에 비교

```
TOPIC (pub-sub) — fire-and-forget broadcast
   Pub ──msg──▶ Sub               # 1-way, 0.5 RTT, 가장 가벼움

SERVICE (request-response) — RPC
   Client ──req──▶ Server         # 2-way, 1.5 RTT
          ◀──resp── Server        #   ack 필요한 짧은 작업

ACTION (goal + feedback + result) — 긴 작업
   Client ──goal──▶ Server        # goal accept
          ◀──ack── Server
          ◀──feedback── Server   # 진행률 stream
          ◀──feedback── Server
          ◀──result── Server     # 최종 결과
```

| 특성 | Topic | Service | Action |
|---|---|---|---|
| 통신 방향 | 1-way | 2-way (RPC) | goal + 진행률 + 결과 |
| RTT | 0.5 | 1.5 | 2× service + feedback stream |
| 송신측 wait | 없음 (즉시 return) | 응답까지 block | goal accept만 wait, 결과는 비동기 |
| QoS | 자유 (best-effort/reliable, latched 가능) | RELIABLE 강제 | RELIABLE 강제 |
| 취소 | 없음 | 없음 | 있음 (Cancel) |
| 적합 | stream/broadcast/notification | 짧은 RPC, ack 필요 | 긴 작업, 진행률, 취소 |
| Latency (localhost) | ~0.5–5 ms | ~10–50 ms | 50–200 ms + 작업시간 |

## 데이터 흐름 비교

같은 시나리오 ("home 모션 시작") 를 3가지 방식으로 보면:

### Topic — fire-and-forget

```
voice (publisher)              ext_control (subscriber)
─────────────                  ─────────────────
publish(msg) ──msg──▶          callback 진입 → 모션 시작
[즉시 return]                  (결과는 voice가 모름)
```

- **장점**: voice 측 0 latency. STT pipeline 멈춤 없음.
- **단점**: 결과 못 받음. 실패 알림 불가.
- **부적합**: "잘 갔는지 알아야 하는" 모션.

### Service — sync RPC

```
voice (client)                 ext_control (server)
─────────────                  ─────────────────
call_async(req)  ──req──▶      handler 진입
[block until resp]             모션 완료까지 wait (5초)
                               response 생성
result = await   ◀──resp──     return
```

- **장점**: 결과 받음.
- **단점**: 5초 모션이면 voice 5초 block. 진행률 모름.
- **부적합**: 긴 작업.

### Action — 진행률 + 취소 가능

```
voice (action client)          ext_control (action server)
──────────────────             ─────────────────────────
send_goal_async(goal) ──goal──▶ goal_callback → ACCEPT
handle = ack          ◀──ack── 
                                execute_callback 시작
                      ◀──fb──   feedback (planning)
                      ◀──fb──   feedback (executing)
                      ◀──fb──   feedback (90%)
                                완료
                      ◀──result── result (success=true)
result.success
```

- **장점**: 진행률 + 결과 + 취소. voice는 비동기로 다른 일 가능.
- **단점**: 가장 무거운 통신 (DDS topic 8개 사용).
- **적합**: 긴 모션, navigation, 진행 표시 필요한 작업.

## 내부 메커니즘 — DDS 관점

ROS2의 통신 primitive는 모두 DDS topic 위에 빌드.

| ROS2 primitive | DDS topic 수 | 추가 layer |
|---|---|---|
| Topic | 1개 | 없음 |
| Service | 2개 (Request, Reply) | request_id 매칭 |
| Action | 8개 | 3 service (goal/cancel/result) + 2 topic (feedback/status) 합성 |

즉 **Action은 ROS2의 primitive가 아니라 합성된 추상화**입니다. `ros2 topic list --include-hidden-topics` 로 내부 topic 확인 가능.

```bash
$ ros2 topic list --include-hidden-topics | grep move_to_pose
/ur5/move_to_pose/_action/feedback
/ur5/move_to_pose/_action/status
/ur5/move_to_pose/_action/send_goal/_request
/ur5/move_to_pose/_action/send_goal/_reply
/ur5/move_to_pose/_action/cancel_goal/_request
/ur5/move_to_pose/_action/cancel_goal/_reply
/ur5/move_to_pose/_action/get_result/_request
/ur5/move_to_pose/_action/get_result/_reply
```

## 임베디드 비유

| ROS2 | 임베디드 비유 | 핵심 |
|---|---|---|
| Topic | GPIO interrupt + flag set | 송신 즉시 복귀, 수신 비동기 |
| Service | synchronous SPI/I2C transaction | 응답 비트까지 block |
| Action | DMA + progress IRQ + completion IRQ | 시작 후 비동기 진행, 진행률·결과 callback |

C 함수 비유:

```c
void publish_event(event_t e);                        // Topic: 즉시 return
result_t request_data(request_t req);                  // Service: 응답까지 block
goal_handle_t start_long_task(                         // Action: 비동기 + callback
    goal_t goal,
    progress_callback_t on_progress,
    result_callback_t on_done
);
```

## QoS — Topic만 자유도가 높음

| QoS 항목 | Topic | Service / Action |
|---|---|---|
| Reliability | BEST_EFFORT 또는 RELIABLE 선택 | RELIABLE 강제 |
| Durability | VOLATILE 또는 TRANSIENT_LOCAL (latched) 선택 | VOLATILE 강제 |
| History | KEEP_LAST(N) / KEEP_ALL 선택 | 정해짐 |

**QoS 매칭**: pub의 QoS가 sub보다 "강하거나 같아야" 통신 가능. 예:
- pub RELIABLE + sub BEST_EFFORT → OK (sub이 더 약함)
- pub BEST_EFFORT + sub RELIABLE → 통신 안 됨
- pub TRANSIENT_LOCAL + sub VOLATILE → subscribe는 되지만 latched 첫값 못 받음 (침묵 실패)

## 결정 트리

```
작업이 긴가? (>1초)
├─ YES ──▶ 진행률/취소 필요?
│         ├─ YES ──▶ Action
│         └─ NO  ──▶ Service (긴 RPC)
└─ NO  ──▶ 결과를 호출 측이 사용해야 하나?
          ├─ YES ──▶ Service
          └─ NO  ──▶ Topic (fire-and-forget)
```

## 실전 예시 — `ur5_ext_control`

| 인터페이스 | 종류 | 이유 |
|---|---|---|
| `/ur5/move_to_pose` | Action | 길고, 취소 필요, 진행률 publish |
| `/ur5/ext/emergency_stop` | Service | 짧은 RPC, ack 필요 |
| `/ur5/ext/recover` | Service | 응답 메시지 (success+detail) 필요 |
| `/ur5/motion_state` | Topic | UI/모니터링 broadcast |
| `/io_and_status_controller/robot_program_running` | Topic (latched) | 상태 broadcast + 신규 sub도 즉시 현재값 |
| `/joint_states` | Topic (high-rate, ~125Hz) | sensor stream |
| `/urscript_interface/script_command` | Topic | fire-and-forget gateway |

## 자주 헷갈리는 부분

### 1. Service vs Topic의 robot 정지 latency

estop처럼 "robot이 정지하기까지의 시간"이 중요한 경우, service와 topic 차이는 **거의 없음**:

```
robot 정지 시작 = handler가 stopj publish하는 시점
                = client request 도달 + executor pickup + handler 진입
```

이 timing은 service/topic 비슷. **차이는 "client가 응답 받는 시점"** — 이게 voice STT pipeline의 responsiveness에 영향.

→ estop 자체의 robot 도달 latency를 줄이는 건 ROS layer가 아니라 robot driver / 펌웨어 측 일.

### 2. Action의 feedback 누락

Action feedback은 BEST_EFFORT topic이 아니라 RELIABLE이지만, executor가 바쁘면 enqueue되어 늦게 도달 가능. 진행률 시각화는 어느 정도 누락 허용 가능한 설계가 안전.

### 3. Service 동시 호출

기본은 **직렬 처리** (callback group이 MutuallyExclusive). 동시 처리하려면 ReentrantCallbackGroup + MultiThreadedExecutor. race 주의.

### 4. Action lifecycle

Action goal은 state machine. `goal_handle.succeed()` / `goal_handle.abort()` / `goal_handle.canceled()` 호출이 state 전이를 trigger. status topic으로 broadcast되므로 **다른 client도 status만 구독해서 진행 watch 가능**.

```
ACCEPTED → EXECUTING → SUCCEEDED
              │      ↘ ABORTED
              ↓
          CANCELING → CANCELED
```

## 요약

- **Topic**: 가장 가벼운 1-way. broadcast/stream/notification.
- **Service**: 짧은 RPC. ack 필요한 작업.
- **Action**: 긴 작업 + 진행률 + 취소. DDS topic 8개로 합성된 high-level layer.

QoS 자유도, latency, lifecycle 등을 고려해 적합한 통신 방식 선택. 실시간성 중요하면 robot driver / 펌웨어 측 latency가 ROS layer보다 큰 비중일 가능성 — 병목 위치 정확히 짚고 최적화.
