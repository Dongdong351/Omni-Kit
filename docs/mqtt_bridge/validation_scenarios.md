# MQTT Bridge 검증 시나리오 (URSim + 실로봇)

`web_bridge` adapter의 6개 cmd 토픽을 URSim과 실로봇(UR5 + OnRobot 2FG7) 양쪽에서
검증하는 시나리오 + 즉시 실행 가능한 명령어 모음. mosquitto_pub로 cmd 발행 →
mosquitto_sub로 evt 회신 관찰.

> 통신 spec: [`web_mqtt_bridge.md`](web_mqtt_bridge.md)
> Adapter 책임: [`backend_handoff.md`](backend_handoff.md)
> 작성: 2026-05-14

---

## 0. 환경 준비 (재부팅 후)

```bash
./scripts/restore_env.sh
```

`ursim` + `voice_robot` + `mosquitto` 모두 떠있고 paho-mqtt 설치된 상태가 됨.
URSim PolyScope에선 별도로 **External Control program 실행** (펜던트 ▶)이 필요.

### 노드 띄우기 (각 별 터미널)

**Term-A — bringup (ext_control + ur_robot_driver + MoveIt)**

URSim:
```bash
docker exec voice_robot bash -lc \
  "source /workspace/omni_kit/install/setup.bash && \
   ros2 launch ur5_ext_control sim.launch.py launch_rviz:=false"
```

실로봇 (UR5 + OnRobot 2FG7):
```bash
docker exec voice_robot bash -lc \
  "source /workspace/omni_kit/install/setup.bash && \
   ros2 launch ur5_ext_control bringup.launch.py robot_ip:=192.168.1.11 launch_rviz:=false"
```

⚠️ 실로봇은 robot_ip + 별도 OnRobot driver launch도 필요 (그리퍼 service 활성화):
```bash
# 별 터미널
docker exec voice_robot bash -lc \
  "source /workspace/omni_kit/install/setup.bash && \
   ros2 launch onrobot_gripper_service onrobot_with_service.launch.py"
```

**Term-B — web_bridge**
```bash
docker exec voice_robot bash -lc \
  "source /workspace/omni_kit/install/setup.bash && \
   ros2 launch web_bridge web_bridge.launch.py robot_id:=2019350996"
```

**Term-C — mosquitto_sub (evt만, status 노이즈 제외)**
```bash
docker exec omnikit-mosquitto mosquitto_sub -h localhost \
  -t 'omnikit/+/evt/event' \
  -t 'omnikit/+/evt/freedrive' \
  -t 'omnikit/+/evt/safety' \
  -t 'omnikit/system/heartbeat' -v
```

**Term-D — mosquitto_pub (cmd 발행 — 각 시나리오)**

> 모든 명령은 `messageId`로 새 UUID 매번 발급 (dedup 회피).

---

## 1. 검증 매트릭스 — URSim vs 실로봇

| 시나리오 | URSim | 실로봇 | 비고 |
|---|---|---|---|
| **상태 push** evt/status 10Hz | ✅ 검증됨 | 🆕 | RTDE 양쪽 동일. joint/pose 값 실측 확인 |
| **cmd/recover** | 단위 테스트만 | 🆕 | URSim에선 protective stop 만들기 어려움. 실로봇은 펜던트 estop 후 시도 |
| **cmd/freedrive enable + auto-timeout** | ✅ 검증됨 | 🆕 | 실로봇은 손으로 직접 자세 변경 확인 |
| **cmd/freedrive disable (수동)** | 미검증 | 🆕 | 위 enable 후 timeout 전에 disable |
| **cmd/move MOVE_HOME** | ✅ 검증됨 | 🆕 | named home pose 동일 |
| **cmd/move 자유 좌표 (MOVE_J)** | ✅ 검증됨 | 🆕 | SUCCESS path + INVALID_MOTION_PLAN path |
| **cmd/move 자유 좌표 (MOVE_L)** | 미검증 | 🆕 | LIN cartesian 직선 이동 |
| **cmd/stop emergency** | ✅ 검증됨 | 🆕 | URScript stopj 양쪽 동일. 2ms latency |
| **동작중 cmd/stop 급정지** | ✅ 검증됨 | 🆕 | STEP_STARTED → EMERGENCY_STOP → STEP_FAILED |
| **cmd/gripper (그리퍼 동작)** | RB-200만 (미연결) | 🆕 | **실로봇만 GRIPPER_DONE 가능**. 빈 손 open/close + 물체 grip |
| **cmd/run_program (pickplace)** | 단위 테스트만 | 🆕 | placeholder waypoint B/D yaml 필요. 9-step 시퀀스 |
| **Idempotency dedup** | ✅ 검증됨 | 🆕 | 같은 messageId 재전송 dropped |
| **evt/safety SafetyMode 전이** | ✅ (cmd/stop으로) | 🆕 | 실로봇은 펜던트 estop도 별도 검증 |

---

## 2. 시나리오별 명령어

### 2.1 상태 push (수동 검증 없음)

Term-B 띄우면 자동 시작. Term-C에서 `evt/status`는 안 보이지만 (필터 제외), `system/heartbeat` 1Hz 흘러야 정상.

별도로 status 보고 싶으면:
```bash
docker exec omnikit-mosquitto mosquitto_sub -h localhost -t 'omnikit/+/evt/status' -v -C 3
```
→ 3개 메시지 받고 종료. URSim 홈 자세 `[0,-90,90,-90,-90,0]` 또는 실로봇 현재 자세 확인.

### 2.2 cmd/recover

URSim은 NORMAL 상태라 recover 호출해도 "already idle" 응답. 실로봇은 펜던트 estop 트리거 후:

```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/recover' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-rec-1\",\"payload\":{\"reason\":\"USER_REQUEST\"}}"
```

기대:
- 정상 상태: `RECOVER_DONE result:SUCCESS message:"already idle ..."`
- estop 후: `RECOVER_DONE`, safety_mode NORMAL 복귀 (evt/safety도 따라옴)
- service unavail: `RECOVER_FAILED BR-006`
- recover 실패: `RECOVER_FAILED RB-300`

### 2.3 cmd/freedrive

**enable (5초 timeout)**
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/freedrive' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-fd-on\",\"payload\":{\"enabled\":true,\"timeoutSeconds\":5}}"
```
→ `evt/freedrive active:true reason:user_request remainingSeconds:5.0`
→ 5초 후 자동 `active:false reason:timeout`
→ **실로봇**: 5초간 손으로 자유 이동 가능 확인

**manual disable (timeout 전)**
```bash
# enable 후 2초 안에 (timeoutSeconds 더 길게 줘서):
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/freedrive' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-fd-on2\",\"payload\":{\"enabled\":true,\"timeoutSeconds\":60}}"
# 2초 후:
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/freedrive' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-fd-off\",\"payload\":{\"enabled\":false}}"
```
→ `active:false reason:user_request` (timeout 아님 확인)

### 2.4 cmd/move

**HOME**
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/move' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-home\",\"payload\":{\"stepOrder\":1,\"actionType\":\"HOME\",\"speed\":0.1,\"acceleration\":0.1,\"dryRun\":false}}"
```
→ `STEP_STARTED actionType:HOME` → `STEP_COMPLETED result:SUCCESS`

**자유 좌표 PTP (MOVE_J, 작은 변위)**
```bash
# URSim 또는 실로봇 현재 위치에서 Z만 +30mm. 작은 변위라 IK 풀기 쉬움.
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/move' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-up-j\",\"payload\":{\"stepOrder\":1,\"actionType\":\"MOVE\",\"motionType\":\"MOVE_J\",\"posX\":-486.9,\"posY\":-109.15,\"posZ\":290,\"rotX\":180,\"rotY\":0,\"rotZ\":90,\"speed\":0.05,\"acceleration\":0.05,\"dryRun\":false}}"
```
→ SUCCESS면 URSim/실로봇에서 Z+30mm 이동 확인.

**자유 좌표 LIN (MOVE_L)**
```bash
# motionType만 MOVE_L로 — cartesian 직선 보장
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/move' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-up-l\",\"payload\":{\"stepOrder\":1,\"actionType\":\"MOVE\",\"motionType\":\"MOVE_L\",\"posX\":-486.9,\"posY\":-109.15,\"posZ\":290,\"rotX\":180,\"rotY\":0,\"rotZ\":90,\"speed\":0.05,\"acceleration\":0.05,\"dryRun\":false}}"
```

⚠️ **실로봇 첫 검증은 `dryRun:true`로 plan만 검증 권장**. 좌표 잘못 잡혔으면 INVALID_MOTION_PLAN 회신, 실제 이동 안 함. SUCCESS면 그제서야 `dryRun:false`로 실행.

### 2.5 cmd/stop

**즉시 emergency stop**
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/stop' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-estop\",\"payload\":{\"reason\":\"USER_REQUEST\",\"graceful\":false}}"
```
→ `STOP_TRIGGERED result:SUCCESS trigger:user`
→ URSim/실로봇 PROTECTIVE_STOP 진입
→ `evt/safety safetyMode:PROTECTIVE_STOP` retain publish
→ 복구는 `cmd/recover` 또는 펜던트 ▶

**동작중 급정지 (가장 중요)**
```bash
# 1. 시간 걸리는 이동 (멀리 + 느린 속도)
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/move' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-long\",\"payload\":{\"stepOrder\":1,\"actionType\":\"HOME\",\"speed\":0.05,\"acceleration\":0.05,\"dryRun\":false}}"

# 2. 1~2초 후 즉시 stop
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/stop' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-stop-mid\",\"payload\":{\"reason\":\"USER_REQUEST\",\"graceful\":false}}"
```
기대 evt 순서:
1. `STEP_STARTED actionType:HOME` (c-long)
2. `STOP_TRIGGERED SUCCESS` (c-stop-mid)
3. `STEP_FAILED CONTROL_FAILED` (c-long — cancel propagation)
4. `evt/safety PROTECTIVE_STOP`

estop latency ~2~3ms (URSim 측정).

### 2.6 cmd/gripper

⚠️ **그리퍼 service가 살아있어야 SUCCESS path**. URSim 환경에선 그리퍼 service가 안 떠서 5초 timeout → `RB-200`. **실로봇만 `GRIPPER_DONE`** (onrobot_gripper_service launch 필요).

**빈 손 open (release_width 매핑)**
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/gripper' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-grip-open\",\"payload\":{\"width\":70.0,\"force\":40.0}}"
```
→ `GRIPPER_DONE objectDetected:false message:"... actual_width=...mm grip_detected=false"`

**빈 손 close**
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/gripper' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-grip-close\",\"payload\":{\"width\":30.0,\"force\":40.0}}"
```
→ `GRIPPER_DONE objectDetected:false` (빈 손이라 detection 없음)

**물체 grip (실로봇 + 물체 사이에 두고)**
```bash
# 물체를 그리퍼 사이에 두고 width 작게 (물체 두께보다 작게)
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/gripper' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-grip-obj\",\"payload\":{\"width\":20.0,\"force\":40.0}}"
```
→ `GRIPPER_DONE objectDetected:true message:"... grip_detected=true"` (2FG7 brake가 자동 잡음)

### 2.7 cmd/run_program (pickplace)

**전제 조건**:
- ext_control yaml에 `B`, `D`, `home` waypoint 등록되어야 함 (`config/waypoints/`)
- 실로봇 + onrobot_gripper_service 둘 다 띄워야 9-step 시퀀스 완주 (gripper step 2/4/8)

**SUCCESS path 시도** (좌표는 robot 작업 범위 안에서 도달 가능한 두 점):
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/run_program' -q 1 \
  -m "{
    \"messageId\":\"$(uuidgen)\",
    \"correlationId\":\"c-job-1\",
    \"payload\":{
      \"jobId\":1,
      \"jobName\":\"smoke_test\",
      \"source\":{\"posX\":-450,\"posY\":-150,\"posZ\":300,\"rotX\":180,\"rotY\":0,\"rotZ\":90},
      \"target\":{\"posX\":-500,\"posY\":-100,\"posZ\":300,\"rotX\":180,\"rotY\":0,\"rotZ\":90},
      \"homeName\":\"home\",
      \"approachOffsetZ\":30,
      \"speed\":0.05,
      \"acceleration\":0.05,
      \"gripWidth\":30,
      \"releaseWidth\":70,
      \"gripForce\":40,
      \"repeatCount\":1
    }
  }"
```

기대 evt 순서:
1. `JOB_STARTED jobId:1 repeatCount:1`
2. (9-step 실행 — 중간 evt 없음, motion_state 전이만)
3. `JOB_COMPLETED stepsExecuted:N` 또는 `JOB_FAILED RB-400`

**실패 path 진단**:
- `JOB_FAILED BR-007 message:"save_program_service_unavailable"` → ext_control 미기동
- `JOB_FAILED RB-400 message:"save_program: ..."` → SaveProgram 자체 실패 (waypoint B/D 없음 등)
- `JOB_FAILED RB-400 message:"step N ..."` → RunProgram 도중 fail (좌표/그리퍼/IK)

**source/target 누락 fallback** — payload에서 `source`, `target` 키 자체를 빼면 adapter가 PoseStamped의 `frame_id=""`로 비워서 ext_control이 yaml waypoint B/D 좌표 그대로 사용 (override 비활성). 좌표가 yaml에 이미 검증된 값으로 박혀 있을 때 유용:
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/run_program' -q 1 \
  -m "{\"messageId\":\"$(uuidgen)\",\"correlationId\":\"c-job-yaml\",\"payload\":{\"jobId\":1,\"homeName\":\"home\",\"approachOffsetZ\":30,\"speed\":0.05,\"acceleration\":0.05,\"gripWidth\":30,\"releaseWidth\":70,\"gripForce\":40,\"repeatCount\":1}}"
```
주의: source/target에 빈 dict (`{}`)나 모든 좌표 0을 넣으면 override가 (0,0,0) m으로 들어가 IK 실패 (`RB-100`). **누락(키 자체 없음) ≠ 빈 dict** — fallback 활성하려면 키 자체를 보내지 말 것.

진행 중 동작 관찰은 별도 status sub로:
```bash
docker exec omnikit-mosquitto mosquitto_sub -h localhost \
  -t 'omnikit/+/evt/status' -v 2>&1 | grep -E 'motionState|currentPosX' | head -50
```
motionState `idle` → `running_program` → `idle` 전이 확인.

### 2.8 Idempotency dedup

```bash
# 첫 번째 — 처리됨
MID=$(uuidgen)
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/stop' -q 1 \
  -m "{\"messageId\":\"${MID}\",\"correlationId\":\"c-dup\",\"payload\":{\"reason\":\"test\",\"graceful\":true}}"

# 두 번째 — 같은 messageId, 두 번째는 dropped
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/stop' -q 1 \
  -m "{\"messageId\":\"${MID}\",\"correlationId\":\"c-dup\",\"payload\":{\"reason\":\"test\",\"graceful\":true}}"
```

→ Term-B의 web_bridge 로그:
- 첫 번째: `mqtt rx ... cat=stop correlationId='c-dup' ...`
- 두 번째: `mqtt rx ... messageId '...' already seen — dropped (idempotent dedup)`

---

## 3. 실로봇 안전 가이드라인

URSim과 다른 안전 고려사항:

1. **첫 cmd/move는 `dryRun:true`** — plan만 검증 후 좌표/속도 확인되면 `dryRun:false`로
2. **vel/acc 초기 0.05** — 0.1 이상은 검증 후 점진 증가
3. **좌표 범위** — UR5 reach 850mm 한계, base 좌표 ROS와 펜던트 다름 (메모 `project_ur_base_link_vs_base` 참조)
4. **cmd/stop 즉시 가능 상태** — 동작 검증 중엔 Term-D에 emergency stop 명령 미리 준비
5. **그리퍼 첫 검증은 빈 손** — open/close 동작만 확인. 물체 grip은 그 다음
6. **펜던트 ▶ 또는 estop 버튼** — adapter 외 별도 안전망. 모터 락 즉시 가능
7. **External Control program** — 펜던트에서 항상 ▶ Play 상태 유지. 멈추면 ROS 명령이 robot에 전달 안 됨
8. **freedrive 사용 시** — auto-timeout으로 자동 해제. 또는 cmd/stop이 강제 해제

### 실로봇만 가능한 추가 검증

| 검증 | 방법 |
|---|---|
| **그리퍼 실 grip 동작** | cmd/gripper width=20 force=40로 물체 잡기. `objectDetected:true` 확인 |
| **펜던트 estop 버튼** | 누름 → evt/safety `EMERGENCY_STOP` 또는 `PROTECTIVE_STOP` retain publish 확인 |
| **펜던트 External Control program 중지** | ▶ 정지 → robot_program_running false → evt/event 또는 status 변화 |
| **TCP pose accuracy** | evt/status `currentPosX/Y/Z` vs 펜던트 표시값 비교. 1mm 이내 일치 기대 |
| **vel/acc scaling 실측** | 동일 cmd/move speed=0.1 vs 0.5 동작 시간 비교 |
| **safety_limits 초과** | 작업 범위 밖 좌표 cmd/move → INVALID_MOTION_PLAN 또는 펜던트 거부 |

---

## 4. 결과 매핑 — backend 측 처리 참고

검증 후 evt 결과는 backend가 다음과 같이 처리하면 됨 (참고용):

| evt | backend 측 처리 |
|---|---|
| `JOB_STARTED` | `recipe_log` INSERT (status='RUNNING') |
| `JOB_COMPLETED` | `recipe_log` UPDATE (status='COMPLETED', endedAt) + robot_status='IDLE' |
| `JOB_FAILED` | `recipe_log` UPDATE (status='FAILED') + alerts INSERT |
| `STEP_COMPLETED`/`STEP_FAILED` | (현재 cmd/run_program엔 안 옴 — cmd/move는 옴) |
| `STOP_TRIGGERED trigger:user` | `recipe_log` status='STOPPED', robot_status='ERROR' |
| `STOP_TRIGGERED trigger:external` | (펜던트 estop 등 외부 — `motion_state: error` 진입) |
| `GRIPPER_DONE` | gripper 상태 표시 (objectDetected 활용) |
| `RECOVER_DONE` | robot_status='IDLE' |
| `evt/safety PROTECTIVE_STOP` | 알림 banner + UI에 safety 표시 |

상세는 [`web_backend_integration.md`](web_backend_integration.md) §시나리오 참조.

---

## 5. 검증 체크리스트

검증 진행 시 확인할 항목 — 한 줄씩 체크:

### URSim 측 (기존 검증 + 신규)

- [x] evt/status 10Hz 흐름
- [x] cmd/freedrive enable + auto-timeout
- [ ] cmd/freedrive manual disable
- [x] cmd/move MOVE_HOME
- [x] cmd/move MOVE_J SUCCESS
- [x] cmd/move INVALID_MOTION_PLAN
- [ ] cmd/move MOVE_L
- [x] cmd/stop emergency
- [x] 동작중 cmd/stop
- [ ] cmd/recover (URSim에선 NORMAL 상태 응답만)
- [ ] cmd/run_program SUCCESS (waypoint B/D yaml 등록 필요)
- [x] Idempotency dedup
- [x] evt/safety SafetyMode 전이

### 실로봇 측 (전체 신규)

- [ ] 컨테이너 띄우기 + paho-mqtt 설치
- [ ] bringup robot_ip=192.168.1.11 connect 성공
- [ ] onrobot_gripper_service launch (별도)
- [ ] evt/status 실 robot 값 확인 (joint/pose accuracy)
- [ ] cmd/move MOVE_HOME (dry_run → 실 이동)
- [ ] cmd/move MOVE_J 작은 변위 (dry_run 후 실 이동)
- [ ] cmd/move MOVE_L cartesian
- [ ] cmd/stop emergency + 펜던트 buttonton
- [ ] 동작중 cmd/stop 급정지
- [ ] cmd/freedrive 손으로 자세 변경
- [ ] cmd/gripper 빈 손 open/close (objectDetected:false)
- [ ] cmd/gripper 물체 grip (objectDetected:true)
- [ ] cmd/run_program 9-step pickplace (실 물체)
- [ ] cmd/recover 펜던트 estop 후 복구

---

## 6. 진단 가이드

검증 도중 막혔을 때:

| 증상 | 첫 의심 | 확인 명령 |
|---|---|---|
| Term-B에 mqtt rx 로그 없음 | broker 연결 또는 topic 오타 | `docker logs voice_robot 2>&1 \| tail` (subscribed 확인) |
| `messageId already seen — dropped` | 같은 UUID 재전송 | 매번 `$(uuidgen)` |
| Term-A connection retry | ursim 또는 robot_ip unreachable | `./scripts/start_ursim.sh` 또는 실로봇 ping |
| `Could not contact controller_manager` | spawner 너무 빠름 | ext_control 더 기다림 (~30초) |
| cmd/move INVALID_MOTION_PLAN | 좌표 도달 불가 | dryRun:true로 plan 검증 + 좌표 축소 |
| cmd/move CONTROL_FAILED | URSim External Control program 정지 | 펜던트 ▶ 다시 |
| cmd/gripper RB-200 | gripper service 미가용 | URSim은 정상, 실로봇은 `onrobot_gripper_service` launch |
| cmd/run_program BR-007 | save/run program service 미가용 | ext_control bringup 확인 |
| cmd/run_program RB-400 save_program | waypoint B/D 미등록 | `ros2 service call /ur5/ext/list_waypoints ...` |
| "unexpected goal response" | action server 중복 | `docker restart voice_robot` |
| sequence size exceeds remaining buffer | rmw_fastrtps 경고 | 무시 가능 (실 동작 영향 X) |

---

## 변경 이력

| 날짜 | 변경 |
|---|---|
| 2026-05-14 | 초안 — URSim + 실로봇 검증 매트릭스 + cmd 6종 + 안전 가이드 + 진단 표 |
