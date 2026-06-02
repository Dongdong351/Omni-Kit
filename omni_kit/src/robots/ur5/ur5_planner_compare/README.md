# ur5_planner_compare

> **PPT 발표용 로컬 데모 — remote에 push하지 않음.**
> Pilz PTP vs OMPL 경로 비교를 RViz에 한 화면에 시각화한다.

## 핵심 메시지

- **OMPL (RRT 기반)**: 같은 motion request에 매번 **다른** joint-space 경로를 만든다. RViz에서 빨간 LINE_STRIP N개가 산만하게 펼쳐짐.
- **Pilz PTP**: 같은 request에 항상 **동일한** joint-space 시간 최적 보간. RViz에서 초록 LINE_STRIP 1줄.

같은 시작(흰 sphere) → 끝(흰 sphere)인데도 OMPL의 경로 형상이 매번 다르다는 점이 한눈에 보인다.

## 사전 조건

- `omni_kit/src/robots/ur5/ur5_ext_control/launch/moveit_pilz.launch.py`가 빌드되어 있어야 함 (multi-pipeline 보장).
- `ur_description`, `ur_moveit_config` (external/Universal_Robots_ROS2_Driver) 설치되어 있어야 함.
- 본 데모는 **plan 전용** — 실 로봇이나 controller spawn 불필요. `move_group`만 떠 있으면 충분.

## 환경 가정

- `voice_robot` 컨테이너는 `--network=host`로 떠 있어 host와 같은 DDS 도메인 공유.
- 컨테이너에 X11 forwarding이 없어 RViz는 **host에서 띄운다.**
- host에 `ros-humble-ur-*` 가 apt로 설치되어 `ur_description` 사용 가능.

## 빌드 (터미널 1 — voice_robot 컨테이너 안)

```bash
docker exec -it voice_robot bash
cd /workspace/omni_kit
colcon build --packages-select ur5_planner_compare --symlink-install
source install/setup.bash
```

## 실행 — 2 터미널

### 터미널 1 (docker 안) — move_group + compare_node

```bash
ros2 launch ur5_planner_compare compare.launch.py
```

기본값: OMPL 5회 + Pilz PTP 1회, 8초마다 자동 재plan.

파라미터 튜닝:
```bash
ros2 launch ur5_planner_compare compare.launch.py \
  ompl_attempts:=8 \
  loop_period_sec:=12.0 \
  allowed_planning_time:=8.0
```

### 터미널 2 (host) — RViz만 단독

```bash
source /opt/ros/humble/setup.bash
rviz2
```

`robot_state_publisher` / `joint_state_publisher`는 docker 안에서 함께 뜨므로 host 측은 RViz만 띄우면 됨.

## RViz 1회 셋업 (host RViz 안에서)

1. **Fixed Frame**: `world` (또는 `base_link`) 로 변경
2. `Add` → `By topic` 탭
   - `/robot_description` → `RobotModel` 추가
   - `/planner_compare/markers` → `MarkerArray` 추가
3. (옵션) `File → Save Config As ...` 로 저장하면 다음부터 자동 로드

## 안 보일 때 빠른 진단

```bash
# host 측
source /opt/ros/humble/setup.bash
echo $ROS_DOMAIN_ID         # 비어있거나 0 (docker와 동일해야)
ros2 topic list | grep -E "robot_description|planner_compare"
ros2 run tf2_ros tf2_echo world base_link --timeout 5

# docker 측 (다른 터미널)
docker exec voice_robot bash -lc 'source /workspace/omni_kit/install/setup.bash && ros2 node list'
# /robot_state_publisher /joint_state_publisher /move_group /planner_compare_node 4개가 보여야 정상
```

## 시각 자료

- **빨강 가는 선 N개** — OMPL 시도 N회 (alpha 0.5)
- **초록 굵은 선 1개** — Pilz PTP
- **흰 sphere 2개** — start joint, target joint의 TCP 위치 (FK 결과)

전부 `base_link` 기준.

## 발표 캡처 팁

- RViz View → Orbit camera로 비스듬한 각도 잡으면 OMPL의 우회 경로가 입체적으로 드러남
- `loop_period_sec`를 길게(15초 이상) 잡으면 1 cycle 안에 캡처/스크린샷 여유 있음
- OMPL 경로 다양성을 더 강하게 보이려면 `ompl_attempts`를 10 이상으로

## 알려진 한계

- **Pilz LIN은 자동화 대상에서 제외**: LIN은 cartesian 직선 보간이라 joint goal로 호출 시 IK 실패율이 높음. 필요하면 RViz의 `MotionPlanning` panel에서 직접 `Planner: PILZ / LIN` 선택해 비교.
- start/target은 hardcoded (`START_JOINTS`, `TARGET_JOINTS` in `compare_node.py`) — 다른 자세로 보고 싶으면 코드 수정.
- `move_group`이 startup하는 동안(약 5~10초) compare_node는 `/plan_kinematic_path` 대기 — 처음 로그가 한 박자 늦게 나오는 게 정상.

## 파일

- [compare_node.py](ur5_planner_compare/compare_node.py:1) — plan + FK + MarkerArray 노드
- [compare.launch.py](launch/compare.launch.py:1) — moveit_pilz include + compare 노드
- [package.xml](package.xml:1) — ament_python
