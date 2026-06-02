# ur5_rtde_control

UR5 8슬롯 픽플레이스 컨트롤러 — **ur_rtde 라이브러리 기반**.
`ur5_waypoint_controller`(MoveIt + passthrough_trajectory)와 동일한 흐름을
ur_rtde 직접 호출로 다시 구현했다.

## 왜 만들었나

- **MoveIt 의존성 제거** — `compute_ik`/`compute_fk`/`compute_cartesian_path` 서비스 호출 없음
- **ur_robot_driver/ur_moveit_config 불필요** — RTDE 채널만으로 충분
- **코드량 감소** — `cartesian_motion.py`(~250줄) + Plan A 단일 segment 트릭이
  ur_rtde의 `moveL` 한 줄로 대체
- **실시간성** — RTDE는 binary 프로토콜에 자체 control script가 cubic 보간 처리.
  LLM+Vision 통합 시 30Hz 카메라 feedback에 즉시 반영 가능
- **`ur5_waypoint_controller`와 정량 비교 가능** — 동일 슬롯·속도·동작 패턴

## 구조

```
ur5_rtde_control/
├── config/slots.yaml              # 8 슬롯 정의 (ur5_waypoint_controller와 동일)
├── ur5_rtde_control/
│   ├── slot_runner.py             # 메인 노드 (run_pick_place / move_to_slot / benchmark)
│   ├── rtde_motion.py             # ur_rtde wrapper (FK/IK/moveJ/moveL + 자동 복구)
│   ├── slot_loader.py             # slots.yaml 파서
│   ├── command_source.py          # Keyboard / RosTopic 입력
│   └── prompt.py                  # /dev/tty I/O 헬퍼
└── launch/slot_runner.launch.py
```

## 명령 매핑

| 입력 | 동작 |
|---|---|
| `<src><tgt>` (1-8 두 자리) | source 슬롯에서 잡아 target 슬롯에 놓기 |
| `m<slot>` (1-8) | 슬롯 자세로 이동 후 정지 (above 거쳐 cartesian descent) |
| `b` | **벤치마크**: 1→5, 2→6, 3→7, 4→8 자동 실행 + 사이클 시간 측정 |
| `z` | base frame z+ offset 검증 |
| `q` / Ctrl-C | 종료 |

키 매핑: `1~4` = pick_1~4, `5~8` = place_1~4

## 실행

### 일반 사용

```bash
cd ~/S14P31S303/omni_kit
source install/setup.bash

# 터미널 1: 그리퍼 드라이버 (gripper_enable=true 시)
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7

# 터미널 2: slot_runner — ur_control / ur_moveit 불필요!
ros2 launch ur5_rtde_control slot_runner.launch.py
```

### 벤치마크 모드 (ur5_waypoint_controller와 비교)

```bash
ros2 launch ur5_rtde_control slot_runner.launch.py gripper_enable:=false
# 'b' 입력
```

출력 예:
```
[bench] cycle 1: pick_1 → place_1 = 8.342s
[bench] cycle 2: pick_2 → place_2 = 8.187s
[bench] cycle 3: pick_3 → place_3 = 8.295s
[bench] cycle 4: pick_4 → place_4 = 8.221s
[bench] total = 33.045s, mean cycle = 8.261s
```

## 펜던트 사전 조건

PolyScope 3 (CB3)에서 ur_rtde가 자동으로 control script를 push하려면:

1. **Welcome Screen 또는 빈 program 페이지** 상태 (이전 program 잔재 없어야 함)
2. **Robot mode = RUNNING (7)** — Initialize Robot 완료
3. **Safety mode = NORMAL (1)**

이전에 `ur_control.launch.py`(External Control URCap)를 띄웠다면 펜던트
좌상단 햄버거 → File → Discard 또는 Exit으로 idle 복귀 후 시작.

## 자동 복구 (penada Move 탭 jog 후)

펜던트의 Move 탭에서 manual jog는 reverse socket을 끊어
ur_rtde control script를 죽인다. 이 경우 다음 motion 명령 직전에
`RTDEControlInterface`를 재생성해서 자동 복구. **launch 재시작 불필요**.

```
[slot_runner] ⚠ control program 멈춤 감지 — 자동 재시작 시도
[slot_runner] ✓ control program 재시작 성공
```

## ur5_waypoint_controller와의 차이

| 항목 | ur5_waypoint_controller | ur5_rtde_control |
|---|---|---|
| 기반 | MoveIt + passthrough_trajectory_controller | ur_rtde 직접 (RTDE + Reverse socket) |
| 의존 launch | `ur_control.launch.py` + `ur_moveit.launch.py` | **없음** |
| IK/FK | `/compute_ik`, `/compute_fk` 서비스 | `RTDEControlInterface.getInverseKinematics/getForwardKinematics` |
| Cartesian | `/compute_cartesian_path` + 단일 segment 압축 | `RTDEControlInterface.moveL` 한 줄 |
| 떨림 방지 | `cartesian_min_seg_sec=1.0` 트릭 필요 | 자체 control script가 자동 처리 |
| 벤치마크 모드 | 없음 | `b` 키 |
| 자동 복구 | 없음 | 있음 |

## STT 통합

ur5_waypoint_controller와 동일한 `/ur5_command` 토픽 인터페이스 (std_msgs/String).

```bash
ros2 launch ur5_rtde_control slot_runner.launch.py command_source:=topic

# 다른 노드에서:
ros2 topic pub --once /ur5_command std_msgs/String "data: '15'"   # pick_1 → place_1
ros2 topic pub --once /ur5_command std_msgs/String "data: 'b'"    # 벤치마크
ros2 topic pub --once /ur5_command std_msgs/String "data: 'm3'"   # pick_3로 이동
```
