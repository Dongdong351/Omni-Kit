# 알려진 이슈 (검토 대기)

ur5_ext_control + web_bridge 작업 중 발견됐지만 아직 정정 안 한 이슈. 새 작업 시 영향받는지 체크. 해결되면 항목 제거.

> 우선순위/검토 시점은 작업자 결정. 사용자가 인지하고 있는 항목입니다.
>
> 이 문서는 `~/.claude/projects/-home-sf-S14P31S303/memory/project_known_issues.md` (Claude auto memory)와 동기화됩니다. 변경 시 두 곳 모두 갱신 부탁드립니다.

---

## ISSUE-1: ProgramRunner LIN multi-segment "둑둑둑" 끊김

**발견**: 2026-05-07

### 증상
`run_program`에서 LIN motion이 연속될 때 (예: pickplace template의 LIN 하강 → action → LIN 상승) 매 segment 사이 robot이 완전 정지하면서 "둑둑둑" 끊기는 느낌. vel_scale=0.4, acc_scale=0.2에서 두드러짐.

### 원인 (가설)
ProgramRunner가 매 step을 별도 `PilzClient.plan_and_execute` 호출. 각 호출은 단일 trajectory만 생성:
```
LIN segment 1: 0 → 가속 → cruise → 감속 → 0 (완전 정지)
              ↓ Python wait + 다음 plan 시작
LIN segment 2: 0 → 가속 → cruise → 감속 → 0 (완전 정지)
```
Pilz의 trapezoid profile + segment 사이 0속도 정지 = 둑둑 패턴이 코드 구조상 필연.

### 해결 방향 (검토 대기)
1. **Pilz `MoveGroupSequence` action**: multi-segment를 단일 trajectory로 plan, blend_radius로 segment 간 부드러운 전환. ProgramRunner가 같은 motion type 연속 step을 묶어 한 번에 보내야.
2. 또는 ros2_control의 `JointTrajectoryController`가 trajectory append 지원하는지 검토.
3. 또는 단순 trick — segment 사이 dwell 시간 0 + acc 더 낮춤 (workaround, 근본 해결 X).

### 영향
- pickplace 정밀도엔 영향 X (정지 → 시작 패턴이지만 정확히 stop 후 시작하므로 오차는 vel/acc tolerance 안)
- 부드러움 / 사용자 체감 품질 영향
- gripper grip 안정성에 약간 영향 가능 (충격 진동)

### 해결 시점 신호
- "program runner LIN 끊김" 또는 "blend" 키워드로 작업 요청
- pickplace 정밀 inspection 필요해질 때

---

## ISSUE-2: Pilz PTP 종료 자세가 IK 8-solution 중 의도하지 않은 쪽으로 고정

**발견**: 2026-05-12

### 증상
`cmd/move actionType=MOVE motionType=MOVE_J`로 cartesian goal 보내면 motion plan은 성공하지만 도착 자세가 의도와 다름. Pilz가 OMPL보다 plan 일관성 있다고 알려졌지만 종료 자세가 한쪽 IK solution으로 고정.

### UR5 IK 8-solution 구조
6-DOF 산업용 arm은 같은 TCP pose에 대해 일반적으로 **8개 IK solution**이 존재. 세 binary 축의 조합:

| 축 | 옵션 A | 옵션 B | 영향 |
|---|---|---|---|
| **shoulder** | left | right | base에서 봤을 때 어깨가 안쪽/바깥쪽 |
| **elbow** | up | down | 팔꿈치 위로 들리는지 아래로 처지는지 |
| **wrist** | no_flip | flip | 손목이 180° 뒤집힌 자세 |

2³ = 8 solution. PolyScope/UR 펜던트는 IK solver에 명시적 hint를 줄 수 있지만, MoveIt2 Pilz는 기본적으로 "closest to current joint state"만 사용 — 시작 자세에 따라 어느 쪽으로 풀리는지가 결정됨.

### 원인 (가설)
- Pilz PTP IK = `kinematics_plugin` (KDL 또는 TRAC-IK)이 closest 기준으로 한 solution만 반환
- MoveToPose action에 `posture_hint` (shoulder/elbow/wrist 옵션) 또는 `joint_seed` 전달 메커니즘 부재
- 현재는 시작 자세 dependent — 같은 TCP goal에도 시작 자세 바뀌면 elbow up/down 뒤집힐 수 있음

### 해결 방향 (검토 대기)
1. **MoveToPose action 인터페이스 확장**: 다음 필드 중 하나 또는 조합 추가
   - `joint_seed: float64[6]` — IK seed_state 명시 (특정 자세 근처 solution 선택)
   - `posture_hint: { shoulder: "left"|"right"|"AUTO", elbow: "up"|"down"|"AUTO", wrist: "no_flip"|"flip"|"AUTO" }` — 명시적 IK branch
2. **ext_control PilzClient에서 IK 호출 시 seed/hint 반영**: closest_to_seed 또는 posture filter 후 plan
3. **jointAngles 기반 PTP 지원** (간접 해결): web에서 joint goal 직접 명시하면 IK 우회. cmd/move payload에 이미 `jointAngles` 필드가 있지만 web_bridge가 현재 무시 — handler에서 활용 시 같이 해결

### 우선순위 추천
- 단기: `jointAngles` 처리 (3번) — web이 이미 step에 joint값 저장하므로 가장 빠른 우회. **cmd/move_joint 신설(2026-05-15 결정)로 부분 해결될 예정**
- 중기: `joint_seed` (1-a) — Pilz IK 호출 시 seed로 사용
- 장기: `posture_hint` (1-b) — UR 펜던트 같은 UX. SQL `step.params_json`에 hint 저장도 가능

### 영향
- web→robot 통신 layer와 무관 (motion planning + IK 영역)
- cmd/move SUCCESS path 의미는 STEP_COMPLETED지만 종료 자세 사용자 의도 불일치 가능
- JOB-006 multi-step 시퀀스에서 step 간 자세 연속성 깨지면 충돌/특이점 진입 위험

### 해결 시점 신호
- "elbow up/down", "shoulder left/right", "wrist flip", "자세 hint", "IK seed", "8-solution" 키워드로 작업 요청
- JOB-006 multi-step에서 step 간 자세 연속성 깨질 때
- pickplace 시나리오 자세 불안정 보고

---

## ISSUE-3: cmd/move (MoveToPose action) 좌표 frame 정합

**발견**: 2026-05-14

### 증상
`evt/status`의 `currentPosX/Y/Z`(mm) + `currentRotX/Y/Z`(deg) 값을 그대로 cmd/move payload의 `posX/Y/Z`+`rotX/Y/Z`에 박아 발행하면 IK 실패 (`MoveGroup error_code=-31` / "Unable to find IK solution for tool0"). 좌표가 워크스페이스 가드에 잡히기도 (`safety: target (0,0,-0.179) m outside workspace`).

또한 실로봇 검증(2026-05-15)에서 (498, -200, 259) mm로 cmd/move 발행했지만 STEP_COMPLETED가 0.2초 만에 응답 — plan 후 execute가 실 동작 없이 즉시 완료된 듯. 좌표가 ext_control의 reference_frame="base" 해석에서 실 base_link frame 좌표와 다른 무언가로 변환되는 것으로 보임.

### 원인 (가설)
- `evt/status` pose는 state_cache가 `/tcp_pose_broadcaster`(또는 RTDE pose) 구독 결과를 mm + deg로 변환한 값. base frame은 RTDE base 또는 tool0_controller 기준
- `cmd/move`는 ext_control의 `MoveToPose.action` `reference_frame="base"` 호출. ext_control 내부 변환 후 MoveIt2의 `planning_link=tool0` 기준 IK
- 두 frame이 같지 않음. 또는 변환이 일관되지 않음
- UR ROS `base_link`와 펜던트 `base`는 Z축 180° 회전 차이 — 이 변환을 어느 측에서 어떻게 적용하는지가 안 맞을 가능성

### 영향
- cmd/move (단일 모션 path)의 실 동작이 의도와 다름. dryRun:true에서 planning은 성공하더라도 dryRun:false에서 실 이동 거리/방향 불확실
- cmd/run_program의 source/target pose override는 정상 동작 (ext_control program_runner의 별도 변환 경로). 즉 두 path가 다른 변환 적용 중
- 1차 MVP에서 cmd/move 단독은 actionType=HOME만 안전. 좌표 기반 MOVE는 검증 곤란
- **cmd/move_tcp (2026-05-15 신설)도 같은 path를 쓰므로 동일하게 영향**

### 해결 방향 (검토 대기)
1. state_cache의 pose 출처 topic + reference frame 명시 (코드 주석 + spec docs)
2. cmd/move 단일 motion path의 ext_control 내부 변환 경로와 cmd/run_program path 통일
3. 단기 우회: cmd/move는 actionType=HOME만 권장. 좌표 기반은 cmd/run_program으로

### 영향 영역
- ext_control: action handler 좌표 변환
- web_bridge: state_cache pose 출처 문서화
- spec docs: cmd/move payload posX/Y/Z의 reference frame 명시

### 해결 시점 신호
- cmd/move_tcp 발표 시연 시 TCP +/- 동작이 의도와 안 맞을 때
- backend가 cmd/move 좌표 발행 시 IK 실패 보고

---

## ISSUE-6: onrobot_gripper_service target≈current noop (해결됨)

**발견**: 2026-05-15 (정지용 시연 보고) → **정정 적용 2026-05-15** (commit `46f48a0`, branch `fix/gripper_noop`)

### 증상 (해결 전)
정지용 측 시연 중 `gripper_fail: no_motion_detected: busy never True within 5.0s (action=open target_diameter=55.0mm)` 발화. cmd/run_program 9-step의 release step (pre-pickup reset)에서 자주 재현.

### 원인
- onrobot driver가 `|target_diameter - raw_diameter|` 가 deadband 안이면 noop 처리 (motion 자체가 일어나지 않음)
- busy=False 그대로 유지 → `_wait_motion_cycle`이 busy=True 한 번도 못 봐서 5초 timeout
- 이전 stale frame fix(commit `0c897fc`)에서 motion 보장 위해 엄격하게 설계 → 정상 noop도 fail로 reporting

### 실로봇 재현 (2026-05-15)
- raw_diameter=54.8 → target=55, delta 0.2mm
- busy 시계열 50 sample 모두 False (motion 0)
- 5.0초 timeout + `no_motion_detected` 응답

### 정정 (commit `46f48a0`)
`gripper_service_node._handle_grip`에:
1. **Early SUCCESS**: 초기 status에서 `target ≈ raw_diameter` (delta < EPSILON)이면 즉시 SUCCESS (`already_at_target` message)
2. **Fallback SUCCESS**: 사이클 polling 후에도 결과(raw_diameter) 도달했으면 SUCCESS (`reached_without_busy_cycle` message) — frame miss 보호
3. **파라미터** `target_reached_epsilon_mm` (default 2.0mm) 신설. 2FG7 정밀도 ±0.5mm + 안전 마진

### 재검증 (실로봇)
| Test | delta | 응답 | elapsed |
|---|---|---|---|
| A (40→40, 0.10mm) | <epsilon | `already_at_target` SUCCESS | 1.43s |
| B (40→70, 30mm) | motion | 정상 SUCCESS | 2.12s |

### 영향 영역
- `omni_kit/src/robots/ur5/onrobot_gripper_service/onrobot_gripper_service/gripper_service_node.py`

---

## ISSUE-5: vcs `ur_robot_driver`(2.12.0) ↔ apt `ros-humble-ur-description`(2.10.0) friction_model mismatch

**발견**: 2026-05-15 (정지용 측 시연 진입 시점) → **우회 fix 적용** (develop commit `b7b24a5`)

### 증상
voice_robot:dev 시연 시 `ur_ros2_control_node` SIGABRT(-6) 발화. driver 자체가 죽음.

### 원인
- **apt** `ros-humble-ur-description` 2.10.0 → friction_model GPIO 13건 declare
- **vcs** `Universal_Robots_ROS2_Driver` 2.12.0 → friction_model 미구현
- cross-version mismatch — driver가 declare된 friction_model parameter 처리 못 해서 SIGABRT

동료들 image는 옛 build 시점이라 apt가 2.9.0/2.7.0이라 friction_model 자체 declare 안 됨 → 정합. 5/14 rebuild 시 apt 신버전 흡수하며 mismatch 발화.

### 우회 fix (적용 완료 — develop `b7b24a5`)
- 동료의 옛 .deb를 `dpkg-repack`으로 재구성
- Dockerfile에 apt preferences pin (priority 1001) 박아 옛 버전 고정 (`.docker/apt-preferences/ros-ur-pin`)
- 새 image SHA `9eb0420bbd3d`를 voice_robot:dev로 swap
- vision_waypoint_test_tmux.sh 14 pane spawn + ur_driver "Goal reached" 통과

### 본질적 fix (A 방향 결정 — 발표 후 진행 예정)

**방향**: vcs `Universal_Robots_ROS2_Driver`를 **2.13.0+로 upgrade** (dependencies.repos 수정). 신 apt와 정합되어 pin 제거 가능.

#### A 방향 작업 plan
1. `omni_kit/dependencies.repos`의 `Universal_Robots_ROS2_Driver` version `2.12.0` → `2.13.0` (또는 그 이상 최신 release)
2. driver release notes 검토 — 특히:
   - friction_model 처리 (apt 2.10.0 declare와 정합 확인)
   - ros2_control interface 변경 사항
   - ext_control/web_bridge가 의존하는 service/topic/msg 호환성
3. apt pin 제거 (`Dockerfile`에서 `.docker/apt-preferences/ros-ur-pin` COPY 라인 + `apt-preferences/` 파일 제거)
4. image rebuild + bringup 시작 시 SIGABRT 없는지 확인
5. cmd/recover / cmd/move HOME / cmd/run_program 1회 검증 (regression test)

#### 우회 fix vs 본질 fix 트레이드오프
우회 fix는 옛 apt 버전 pin이라 향후 누군가 rebuild하면 또 동일 mismatch 재발 가능. A 방향은 시점에 driver 영역 담당이 정리.

---

### ⚠️ 통합 시연 시 빠른 진단 checklist

**증상 발생 신호**: 
- `ur_ros2_control_node SIGABRT(-6)` 발화
- bringup 직후 driver 즉시 죽음 — "Goal reached" 같은 정상 로그 도달 X
- 시연 중 ur_robot_driver 재기동 무한 retry

**1차 빠른 진단** (30초):
```bash
# (a) apt pin 파일 존재 확인 — 우회 fix 활성?
docker exec voice_robot ls /etc/apt/preferences.d/ | grep ur-pin

# (b) 현재 ur-description 버전 확인
docker exec voice_robot apt list --installed 2>/dev/null | grep ros-humble-ur-description

# (c) 우회 fix image SHA 비교 — 9eb0420bbd3d가 정합 image
docker inspect voice_robot --format '{{.Image}}'
```

기대값:
- (a): `ros-ur-pin` 파일 존재해야
- (b): `2.9.0` (옛 버전 pin됨) — 만약 `2.10.0+`면 pin 풀린 것
- (c): `9eb0420bbd3d` (또는 그 후 build된 신 image)

**2차 빠른 대응**:

| 상황 | 대응 |
|---|---|
| pin 풀려서 apt가 2.10.0 흡수 | `apt install ros-humble-ur-description=2.9.0-* --allow-downgrades` 또는 정지용 image SHA `9eb0420bbd3d`로 voice_robot:dev swap |
| 새 image build 후 깨짐 | 옛 image (`9eb0420bbd3d`) 로 fallback. 정지용 측 commit `b7b24a5`의 Dockerfile 변경 + `.docker/apt-preferences/ros-ur-pin` 누락 의심 |
| driver 2.13.0+로 upgrade 시도 후 깨짐 | A 방향 작업 미완. dependencies.repos 원복 (2.12.0) + apt pin 유지 |

**도움 받을 사람**: 정지용 (T-41 우회 fix 적용 담당, image rebuild 명령 + commit SHA 보유). slack 또는 직접 컨택.

---

### 영향 영역
- `Dockerfile` apt preferences pin (현재 옛 버전 고정)
- `.docker/apt-preferences/ros-ur-pin` (pin 파일 자체)
- vcs `Universal_Robots_ROS2_Driver` repository 버전 (`omni_kit/dependencies.repos`)

---

## ISSUE-4: ProgramRunner gripper action timeout (해결됨)

**발견**: 2026-05-15 → **정정 적용 2026-05-15**

### 증상 (해결 전)
cmd/run_program 9-step pickplace 발행 시 loop step의 `gripper_open`/`gripper_close` action에서 `gripper_timeout(2.0s)` 발생 → step_failed → JOB_FAILED `RB-400`. 실로봇 검증 중 발견.

### 원인
- `ext_control_params.yaml`의 `gripper_call_timeout_sec: 2.0` 이 너무 짧음
- OnRobot 2FG7 GRIP 명령은 1~3초 정상 소요 (force monitor settle 포함)
- onrobot_gripper_service의 `_wait_motion_cycle`은 busy=True 관찰 후 busy=False 도달까지 polling (수 초)
- ProgramRunner의 2초 timeout이 SUCCESS path 안에서 발화

### 정정 (2026-05-15 적용 — commit 66cee87)
4곳을 8.0초로 변경:
- `omni_kit/src/robots/ur5/ur5_ext_control/config/ext_control_params.yaml:144`
- `omni_kit/src/robots/ur5/ur5_ext_control/ur5_ext_control/program_runner.py:402`
- `omni_kit/src/robots/ur5/ur5_ext_control/ur5_ext_control/node.py:199`
- `omni_kit/src/robots/ur5/ur5_ext_control/README.md:379`

### 잔여 (재검증 대기)
- cmd/run_program SUCCESS path는 정정 후 실로봇에서 재발행해 검증 필요
- timeout 8s가 충분한지는 실 데이터로 확인 (대부분의 GRIP은 2~3초 안 완료 예상)
