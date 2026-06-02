# UR5 slot_runner — 제어 아키텍처

> 이 패키지가 UR 로봇을 어떻게 제어하는가를 한 페이지로.

## 한 줄 요약

**ROS+MoveIt이 IK·궤적을 미리 풀어 joint position 시퀀스로 만들고, UR controller에 통째로 넘긴다.** UR은 받은 시퀀스를 자체 보간으로 따라가기만 함. 펜던트의 `movej`/`movel`을 직접 호출하지 않음.

## 펜던트(URScript) vs 우리 ROS2 방식

### 펜던트 프로그램
```urscript
movej([j0, ..., j5], a=1.2, v=0.5)            # joint motion
movel(p[x, y, z, rx, ry, rz], a=0.5, v=0.1)   # cartesian linear
```
UR 컨트롤러가 IK·궤적·보간·모터 제어 모두 처리. 개발자는 "어디로 가" 만 선언.

### 우리 ROS2 방식
ROS application이 **joint position의 시간표**(`trajectory_msgs/JointTrajectory`)를 만들어 controller에 보냄:
```
points:
  - positions: [j0,  ..., j5 ]   time: 0.0s
  - positions: [j0', ..., j5']   time: 1.0s
```
"0초에 여기, 1초에 여기에 있어야 해" 라는 좌표 시퀀스. UR은 그 시퀀스대로 모터를 돌림.

## 책임 분담

| 단계 | 펜던트(URScript) | 우리 ROS2 |
|------|----------------|---------|
| **IK 풀이** | UR 컨트롤러 | **ROS+MoveIt** (`/compute_ik`, `/compute_cartesian_path`) |
| **Cartesian 보간** | UR 컨트롤러 (`movel`) | **MoveIt** |
| Joint 보간 | UR 컨트롤러 | UR 컨트롤러 (`passthrough_trajectory_controller`) |
| 모터 제어 | UR 컨트롤러 | UR 컨트롤러 |

`passthrough_trajectory_controller`의 역할: "ROS trajectory를 UR이 이해할 형식으로 통째로 전달". motion planning 책임은 ROS 측.

## 두 가지 이동 방식

### A. 큰 이동 — `move_pose_via_joint` (pick_above 등)
```
target pose
  ↓ MoveIt /compute_ik (IK 풀이, seed_joint 근처 해)
target joint
  ↓ trajectory 생성 (시작/끝 2 point)
  ↓ FollowJointTrajectory action
passthrough controller
  ↓
UR: 두 joint config 사이 자체 cubic 보간
```
"끝 joint = [...]" 만 받음. UR이 알아서 부드럽게 보간.

### B. Cartesian 직선 — `move_cartesian` (descent/ascent)
```
시작 pose, 끝 pose
  ↓ MoveIt /compute_cartesian_path (직선을 IK로 풀이)
직선 위 N개 joint config 시퀀스
  ↓ Plan A 압축 (시작/끝 2 point만 추출)
  ↓ controller
UR: 두 joint config 사이 cubic 보간
```
**핵심**: cartesian 직선의 "지능"이 UR 측이 아니라 **ROS+MoveIt 측에 있음**. 펜던트 `movel`처럼 UR이 IK 풀이하는 게 아니라, ROS가 미리 IK 풀어서 joint 시퀀스로 변환 후 보냄.

## 왜 펜던트 `movej`/`movel`을 직접 호출 안 하나

이론적으로는 `/urscript_interface/script_command` 토픽으로 `movej`/`movel` URScript를 보낼 수 있음. 그러나 시도 시 **protective stop** 발생 (실측):

- ur_robot_driver의 External Control 모드가 50ms마다 servo 명령을 보내는 `ext_ctrl.urp` 프로그램을 펜던트에 띄움
- URScript topic으로 별도 `movej`를 보내면 `ext_ctrl.urp`가 강제 종료 → RTDE 단절 → 갑작스런 변화 → protective stop

→ 두 제어 채널을 동시에 쓰면 안 되고, **ROS 표준 방식(trajectory + controller)으로 통일**해야 안전.

## 데이터 흐름 (전체)

```
slot_runner (애플리케이션)
   │ (1) target 결정
   ▼
MoveIt2 서비스 (/compute_ik, /compute_cartesian_path, /compute_fk)
   │ (2) IK·cartesian 풀이 → joint trajectory
   ▼
slot_runner: trajectory 압축(2 point) + 송출
   │ (3) FollowJointTrajectory action
   ▼
passthrough_trajectory_controller
   │ (4) UR이 이해할 형식으로 통째 전달
   ▼
UR 컨트롤러 (External Control / ext_ctrl.urp)
   │ (5) cubic 보간 + 모터 제어
   ▼
모터 회전
```

## STT 통합 관점에서의 의미

STT 측은 위 전체 파이프라인을 **신경 쓸 필요 없음**. `/ur5_command` 토픽에 정규화된 명령 문자열(`"15"`, `"m1"`, `"z"`, `"q"`)만 발행하면 `slot_runner`가 IK·cartesian·모터 제어를 모두 처리. 자세한 내용은 [stt_integration.md](stt_integration.md).
