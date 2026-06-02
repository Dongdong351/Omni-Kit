# omni_kit/src/ — Package layout guide

이 워크스페이스는 **계층(layer) + 도메인(domain) 혼합** 분류로 패키지를 묶는다.
ROS2 워크스페이스 컨벤션을 따르되, 음성·로봇 통합 프로젝트 특성에 맞춰 카테고리를 나눴다.

## 카테고리 트리

```
src/
├── apps/         실행 진입점 — 로봇별 풀스택 통합 launch
├── core/         로봇 무관 도메인 로직 — ABC, safety, waypoints, scenarios
├── interfaces/   ROS2 msg/srv/action 정의 (팀 합의)
├── robots/       특정 하드웨어 드라이버 — UR5, TM30s 등
├── vision/       카메라 + 인식
├── voice/        음성 파이프라인 — audio in → STT → LLM → TTS
└── external/     외부 ROS2 패키지 묶음 (vcs import 타겟, git 무추적)
```

## 카테고리별 상세

### `apps/` — 통합 시나리오 진입점
사용자가 `ros2 launch ur5_voice_app ...`로 실행하는 풀스택 app.
음성 노드 + 로봇 드라이버 + 시나리오 런너를 묶어 한 번에 띄움.
- `ur5_voice_app/` — UR5 + OnRobot 2FG7 + 음성
- `tm30s_voice_app/` — TM30s + 음성

### `core/` — 로봇·하드웨어에 무관한 공통 로직
어떤 로봇이든 동일하게 쓰이는 추상 계층.
- `robot_arm_base/` — `RobotArm`, `GripperDriver` 추상 클래스 (REP-103 SI 단위)
- `safety_guard/` — 워크스페이스 박스 / reach 검증 / 단위 변환 (mm/deg ↔ m/rad)
- `waypoint_store/` — YAML 기반 위치 저장·조회 라이브러리
- `scenario_runner/` — 시나리오 sequence 실행 엔진 (action server)

### `interfaces/` — 팀 합의된 ROS2 인터페이스
`voice_robot_interfaces/` 단일 패키지. msg / srv / action 정의.
**변경 시 팀 MR 리뷰 필수** ([CONTRIBUTING.md](../../CONTRIBUTING.md) 참조).

### `robots/` — 하드웨어 드라이버
각 로봇이 `RobotArm` / `GripperDriver` ABC를 구현.
- `ur5/ur5_arm_driver/` — ur_rtde 기반 UR5 CB3 드라이버
- `ur5/ur5_gripper_driver/` — OnRobot 2FG7 Modbus TCP
- `tm30s/tm30s_arm_driver/` — Techman TM30s
- `ur12e/` — Phase 4 확장 placeholder

### `vision/` — 카메라·이미지 처리
- `realsense_bringup/` — D415 카메라 노드
- `object_detector/` — 객체 탐지 (Phase 3)

### `voice/` — 음성 파이프라인
사용자 음성 → 텍스트 → LLM → 로봇 명령 / TTS 응답.
- `audio_gateway/` — WebSocket 서버 (안드로이드 클라이언트 ↔ ROS2)
- `stt_node/` — Speech-to-Text (faster-whisper)
- `llm_agent/` — Claude Sonnet + tool use → 시나리오 호출
- `tts_node/` — Text-to-Speech (piper-tts)

## 외부 ROS2 의존성

외부 ROS2 패키지(UR 드라이버, OnRobot, `ros2_control` 계열 등)는 `omni_kit/src/external/`에 격리. `omni_kit/dependencies.repos`에 정의된 패키지를 vcs import로 받음.

받기:
```bash
cd omni_kit
vcs import src/external < dependencies.repos
bash ../scripts/setup/post_vcs_import.sh    # ← T-06 패치 (OnRobot URCap 공존)
rosdep update
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
```

`post_vcs_import.sh`는 UR Driver의 RTDE recipe에서 OnRobot URCap과 충돌하는 두 줄을
제거한다. 상세: [`../../scripts/setup/README.md`](../../scripts/setup/README.md).

`external/` 안의 외부 패키지는 git에 추적되지 않음. 추가는 `dependencies.repos`에 항목 추가 + MR. 상세: [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md) §6.

## 의존 그래프

```
[안드로이드 클라이언트]
     ↓ WebSocket
[voice/audio_gateway] → [voice/stt_node] → [voice/llm_agent]
                                                  ↓ tool call
                                          [core/scenario_runner]
                                                  ↓ srv
                              [core/safety_guard] → [core/waypoint_store]
                                                  ↓ srv
                                  [robots/<robot>/*_arm_driver]
                                  [robots/<robot>/*_gripper_driver]
```

상세 인터페이스 정의·단위 정책: [`../../ARCHITECTURE.md`](../../ARCHITECTURE.md)
협업 룰·AI 어시스턴트 가이드: [`../../CONTRIBUTING.md`](../../CONTRIBUTING.md)
