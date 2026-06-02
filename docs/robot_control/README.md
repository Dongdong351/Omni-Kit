# 로봇 제어 정리

ROS2로 UR5 (그리고 향후 Dobot 등)을 제어하면서 배운 것들.
1년 뒤에 다시 봐도 빠르게 감 잡을 수 있게 핵심만.

## 한눈에 보기

```
[Application]                           "이 객체를 잡아라"
   ↓
[Planning]   MoveIt2 + Pilz             PTP/LIN 계산 → JointTrajectory
   ↓
[Execution]  ros2_control + JTC         100ms waypoint를 8ms 명령으로 보간
   ↓
[Vendor]     UR / Dobot / TM 펌웨어     servoJ-등가 처리, dynamics 보정
   ↓
[Hardware]   실제 모터
```

핵심: **위쪽 두 레이어(Application/Planning)는 모든 로봇 공통, 아래 두 레이어는 벤더별**. 그래서 Pilz를 표준 API로 삼으면 4-로봇 통합이 가능해짐.

## 목차

1. [제어 방법 비교 — URCap External Control vs ur_rtde](01_제어_방법_비교.md)
   - 두 가지 방법으로 UR을 ROS2와 연결할 수 있는데 뭐가 다른지
   - 어느 걸 언제 쓰는지

2. [PTP / LIN — Pilz의 모션 타입](02_PTP_LIN.md)
   - PTP ≈ moveJ, LIN ≈ moveL의 진짜 의미
   - 어떤 좌표계에서 직선으로 가는가
   - LIN이 실패하는 케이스

3. [좌표계 함정 — base_link vs base, tool0 vs tool0_controller](03_좌표계.md)
   - 왜 펜던트 좌표와 ROS 좌표가 부호 반전돼 보이는지
   - quaternion vs axis-angle vs RPY

4. [제어 레이어 구조 — Pilz/JTC/벤더 펌웨어가 각자 뭘 하는가](04_제어_레이어.md)
   - 같은 명령을 받아도 UR과 Dobot이 다르게 움직이는 이유
   - 어느 레이어가 표준이고 어느 레이어가 벤더 영역인지
   - 멀티로봇 통합 시 이 구조가 왜 중요한지

## 만든 패키지

- [`ur5_ext_control`](../../omni_kit/src/robots/ur5/ur5_ext_control/) — External Control + MoveIt2 Pilz 기반 제어
  - `MoveToPose.action`: base/tool 좌표계 + PTP/LIN 지원
  - URsim 3.14.3 + 실 PolyScope 3.15.8 검증

## 핵심 함정 요약 (디버깅 시 빠른 참조)

| 증상 | 원인 | 위치 |
|---|---|---|
| 펜던트 X·Y가 명령과 부호 반대 | base_link ↔ base 좌표계 차이 (Z축 π) | [좌표계 함정](03_좌표계.md) |
| LIN이 PLANNING_FAILED | 직선 경로가 singularity 통과 / IK 안 풀림 | [PTP/LIN](02_PTP_LIN.md) |
| 펜던트 jog 후 ROS 명령 timeout | jog가 control program 죽임 | [제어 방법 비교](01_제어_방법_비교.md) |
| `/move_action server unavailable` | move_group 죽음 (보통 Pilz plugin 미설치) | [제어 방법 비교](01_제어_방법_비교.md) |
| `acceleration limit not set for group` | joint_limits.yaml에 group 안 모든 joint의 acceleration 누락 | Pilz 셋업 |
| OMPL plan이 330° 돌아가는 경로 | RRT의 비결정성 + 넓은 joint limit | [PTP/LIN](02_PTP_LIN.md) |
