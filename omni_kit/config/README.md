# `omni_kit/config/` — Runtime configuration

이 디렉토리는 ROS2 노드가 시작 시 읽는 yaml 파일을 보관한다.
노드별 default 값은 코드에 박혀 있고, 여기 yaml이 있으면 override.

## 파일

| 파일/디렉토리 | 사용처 | 스키마 정의 위치 |
|---|---|---|
| `safety.yaml` | `safety_guard_node` — 워크스페이스 바운드, 속도/가속 한계 | PROJECT_BRIEF §12.1 |
| `voice.yaml` | `llm_agent`, `stt_node` — wake word, 확인/취소 키워드 | PROJECT_BRIEF §14.3 |
| `waypoints.yaml` | `waypoint_store_node` — name → Pose (런타임 갱신) | PROJECT_BRIEF §14.1 |
| `scenarios.yaml` | `scenario_runner_node` — 시나리오 step 목록 | PROJECT_BRIEF §14.2 |
| `network/` | 사용자별 PC↔로봇 네트워크 환경 | `network/README.md` 참조 |

## 채움 상태 (2026-04-27)

| 파일 | 상태 | 비고 |
|---|---|---|
| `safety.yaml` | placeholder | Q1(워크스페이스 좌표) 미정 — 실기 측정 후 사용자가 채움 |
| `voice.yaml` | placeholder | Phase 1 진입 시 채움 |
| `waypoints.yaml` | 빈 dict 상태로 시작 | 시연 셋업 시 음성 명령으로 자동 등록 (D-05) |
| `scenarios.yaml` | placeholder | "default" pick & place 시나리오만 먼저 채울 예정 |
| `network/lab.yaml` | 완성 | 동료 환경 |
| `network/jjy.yaml` | 부분 — `ethernet_interface=TBD` | 어댑터 수령 후 사용자가 갱신 |
| `network/sample.yaml` | 템플릿 | 신규 합류자가 copy해서 사용 |

## 단위 정책 (D-13)

- 디스크 yaml에 저장되는 모든 값은 **SI 단위**: meters / radians / Newtons / m·s⁻¹.
- 사람이 읽기 어려운 quaternion이라도 SI 일관성을 우선.
- mm/deg 변환은 `voice_robot_interfaces` srv 핸들러에서만 발생 (PROJECT_BRIEF §8 박스).

## 보안

`network/`의 사설 IP 외에는 **자격 증명·토큰·외부 망 정보 금지**.
의심되는 값이 보이면 commit 전에 잘라내고, 이미 들어간 경우 history rewrite + rotation.
