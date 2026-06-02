# UR5 slot_runner — 다음 작업 (내일 이어가기)

> 마지막 commit: `641eed5 chore(ur5): waypoint_mover 제거 + README 재작성`
> 브랜치: `feat/ur5_waypoint`

---

## 컨텍스트 (다음 세션에서 이 줄들만 보면 OK)

### 작업 위치
- 패키지 root: [omni_kit/src/robots/ur5/ur5_waypoint_controller/](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/)
- 핵심 파일:
  - [slot_runner.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/slot_runner.py) — 메인 노드, 시퀀스 / move_to_slot / move_cartesian / move_pose_via_joint
  - [command_source.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/command_source.py) — 키보드 입력, `SlotCommand` / `MoveToSlotCommand` / `TestZOffsetCommand`
  - [slot_loader.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/slot_loader.py) — `JOINT_NAMES` 상수, slots.yaml 파서
  - [cartesian_motion.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/cartesian_motion.py) — MoveIt2 FK / IK / cartesian_path 클라이언트
  - [config/slots.yaml](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/config/slots.yaml) — 8 슬롯 정의 (pick 4 + place 4)
- 패키지 전체 가이드: [README.md](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/README.md) — 동작 흐름 / 파라미터 / STT 통합 가이드 등 상세 정보 모두 여기
- 제어 아키텍처 1페이지 요약: [control_architecture.md](control_architecture.md) — ROS+MoveIt이 IK·궤적 풀이 후 UR 컨트롤러에 joint 시퀀스 넘기는 구조
- STT 통합 상세: [stt_integration.md](stt_integration.md)

### 빌드 + 실행 (4 launch)

```bash
cd ~/S14P31S303/omni_kit
colcon build --symlink-install --packages-select ur5_waypoint_controller
source install/setup.bash

# 터미널 1: UR5 드라이버 (passthrough 컨트롤러)
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 robot_ip:=192.168.1.11 launch_rviz:=true \
  initial_joint_controller:=passthrough_trajectory_controller

# 터미널 2: 그리퍼
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7

# 터미널 3: MoveIt2
ros2 launch ur_moveit_config ur_moveit.launch.py ur_type:=ur5

# 터미널 4: slot_runner
ros2 launch ur5_waypoint_controller slot_runner.launch.py
```

### 입력 명령 매핑

| 키 매핑 | 입력 형식 | 동작 |
|---------|---------|------|
| 1-4 = pick_1~4, 5-8 = place_1~4 | `<src><tgt>` 두 자리 | 픽플레이스 (`SlotCommand`) |
| 같음 | `m<slot>` | 슬롯 이동 (`MoveToSlotCommand`) ← **이번 안전 규칙 적용 대상** |
| — | `z` / `Z` | +z offset 검증 (`TestZOffsetCommand`) |
| — | `q` / Ctrl-C | 종료 |

---

## 발견한 문제 (2026-04-28 저녁)

`m1` 명령으로 PICK_READY → pick_1로 이동 중, 경로상 pick_3 위치의 블록을 그리퍼가 치고 지나감. `move_to_slot`이 슬롯 자세로 **직접 joint motion**해서 발생.

## 도입할 안전 규칙

> **특정 슬롯으로 이동할 때는 반드시 그 슬롯의 above(z+offset) 위치를 거쳐 cartesian descent로 도달.**

규칙의 정확한 의미는 **target 슬롯에 above를 붙이는 것**이지, 시작점이 아니다. 시작점이 PICK_READY(안전 자세)면 above 추가 안 함.

### 두 명령 비교

| 명령 | 현재 동작 | 새 동작 (규칙 적용 후) |
|------|----------|---------------------|
| `15` (pick_1 → place_1) | ✅ 이미 안전. each above → descent → ascent → next above 패턴 | 변경 없음 |
| `m5` (현재 → place_5) | ⚠️ place_5로 직행 (충돌 위험) | place_5_above → place_5 (cartesian descent) |
| `m1` 후 `m2` 연속 | ⚠️ pick_1에서 pick_2로 직행 (둘 다 낮은 자세, 위험) | pick_1 → pick_1_above (ascent) → pick_2_above → pick_2 (descent) |

## 구현 변경

### 1. `move_to_slot` 변경
파일: [omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/slot_runner.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/slot_runner.py)

```python
def move_to_slot(self, slot: Slot) -> bool:
    """슬롯의 측정 자세로 안전하게 이동.

    1) 만약 현재 위치가 어느 슬롯의 자세와 가까우면 → 그 슬롯의 above로 먼저 ascent
    2) target slot의 above로 joint motion (큰 이동)
    3) target slot으로 cartesian descent (직선)
    """
    # 1) 현재 슬롯에서 출발하는 경우 ascent 먼저
    if self._is_at_slot(self._last_position):
        current_slot_pose = self._cart.get_fk(self._last_position)
        ascent_pose = pose_with_z_offset(current_slot_pose, z_off)
        self.move_cartesian(ascent_pose, "current ascent",
                            velocity=self._approach_v)

    # 2) target above로 joint motion (IK + move_single)
    target_pose = self._cart.get_fk(slot.joint)
    above_pose = pose_with_z_offset(target_pose, z_off)
    self.move_pose_via_joint(above_pose, seed_joint=slot.joint,
                             label=f"→{slot.name}_above")

    # 3) cartesian descent
    return self.move_cartesian(target_pose, f"↓{slot.name}",
                               velocity=self._approach_v)
```

### 2. `_is_at_slot` 헬퍼 추가
현재 joint config(`_last_position`)이 어느 슬롯의 측정 자세와 가까운지 검사.

```python
def _is_at_slot(self, joint_config, tol_rad=math.radians(2.0)) -> bool:
    """현재 joint가 어느 슬롯의 자세와 tol 이내로 가까우면 True."""
    if joint_config is None:
        return False
    for slot in self._slots.all_slots().values():
        if all(abs(a - b) < tol_rad for a, b in zip(joint_config, slot.joint)):
            return True
    return False
```

임계 `tol_rad`는 첫 시도에서 2° (= ~0.035 rad) 정도. 너무 빡빡하면 free drive 후 못 맞춤, 너무 느슨하면 ascent 불필요한 곳에서도 발동.

### 3. (선택) `run_pick_place`에도 동일 안전 강화 검토

현재 `run_pick_place`는 PICK_READY에서 시작한다고 가정. 만약 m 명령으로 슬롯에 머물러 있다가 SlotCommand 입력 시 시작점이 슬롯 → 위 ascent 로직 동일하게 필요.

가장 단순: `run_pick_place` 시작 부분에 `_is_at_slot` 검사 + ascent 추가. 또는 `move_to_slot`과 공유 헬퍼 메서드 `_ascent_if_needed()` 분리.

## 검증 시나리오 (내일 테스트)

1. `m1` (PICK_READY → pick_1): above 거쳐서 가는지, 경로상 다른 슬롯 안전한지
2. `m1` 후 `m2`: pick_1에서 ascent 후 pick_2_above → pick_2
3. `m1` 후 `15`: pick_1에서 ascent 후 pick_1 → place_1 픽플레이스 (시작점이 슬롯이라도 안전)
4. `m1` 후 `m1`: 같은 슬롯 — ascent 후 다시 같은 above → descent (의도적 재정착)
5. `15` 픽플레이스 흐름은 그대로 안전한지 확인

## 다른 후보 작업 (이후 단계)

- **B**: 슬롯 충돌·도달 가능성 사전 검사 (모든 64조합 미리 풀이)
- **D 추가**: 부드러움 더 강화 (`cartesian_min_seg_sec` 1.5초 시도, 또는 다른 접근)
- **STT 통합**: README의 방식 B(`/ur5_command` 토픽 기반 `RosTopicCommandSource`) 실제 구현
- 다른 로봇 패키지 추가 (`omni_kit/src/robots/<robot>/`) — 패턴 입증

## 현재 명령 매핑 요약 (참고)

| 입력 | 동작 |
|------|------|
| `<src><tgt>` (1-8 두 자리) | source 슬롯에서 잡아 target 슬롯에 놓기 (`SlotCommand`) |
| `m<slot>` (1-8) | 슬롯 자세로 이동 (`MoveToSlotCommand`) — **이번 안전 규칙 적용 대상** |
| `z` / `Z` | +z offset 검증 (`TestZOffsetCommand`) |
| `q` / Ctrl-C | 종료 |

키 매핑: 1~4 = pick_1~4, 5~8 = place_1~4
