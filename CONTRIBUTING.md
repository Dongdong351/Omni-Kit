# CONTRIBUTING.md

voice_robot 모노레포 협업 가이드. 사람·AI 어시스턴트 모두 이 문서를 따른다.

## 1. 영역별 담당

Session 4 진입 시점 (D-19, 2026-04-28) 영역 재편 반영. 영역 자율성 원칙(D-15)은 유지 — 다른 영역 결정에 임의 개입 금지.

| 영역 | 담당 |
|---|---|
| `omni_kit/src/voice/` (audio_gateway, stt_node, llm_agent, tts_node) | ssafy (LLM 포함 전체) |
| `omni_kit/src/robots/ur5/` (ur5_arm_driver, ur5_gripper_driver) | 손동완 |
| `omni_kit/src/robots/tm30s/` | 미정 (Phase 4 이후 연기) |
| `omni_kit/src/core/` (waypoint_store, safety_guard, scenario_runner, robot_arm_base) | ssafy 주, 손동완 협력 |
| `omni_kit/src/vision/` (realsense_bringup, object_detector) | 김경한 (R&D 선발, Phase 1 시연 무관, Phase 3 사전 작업) |
| `omni_kit/src/interfaces/voice_robot_interfaces/` | 팀 공동 |
| `web/voice_client_android/` | 웹 개발자 (Kotlin 1명) |
| `web/monitor_dashboard/` | 웹 개발자 (백엔드 1명, 프론트는 둘 다 병행) |

**vision 영역 (R&D 선발)**: Phase 1 시연 범위 외, Phase 3 사전 R&D. 인터페이스(객체 탐지 결과 msg/srv) 정의는 Phase 1.5~2 시점에 ssafy(통합 책임자)와 vision 담당자가 합의 후 `voice_robot_interfaces`에 추가.

**TM30s 영역**: Phase 4 이후 연기. `omni_kit/src/robots/tm30s/` 스켈레톤 + `omni_kit/legacy/tm30s_control_py/`는 그대로 보존 (Phase 4 진입 시 흡수 레퍼런스).

## 2. 참조 문서

- **팀 인터페이스·설계**: [`ARCHITECTURE.md`](./ARCHITECTURE.md) — 인터페이스 명세, 추상 클래스, 단위 정책, AC
- **패키지 가이드**: [`omni_kit/src/README.md`](./omni_kit/src/README.md) — 카테고리·의존 그래프

## 3. 브랜치·커밋 룰

### 브랜치 네이밍
- `feature/<영역-또는-기능>` — 새 기능 (예: `feature/safety_guard`)
- `fix/<영역-또는-이슈>` — 버그 수정 (예: `fix/move_l_return_value`)
- `chore/<주제>` — 인프라·문서·정리 (예: `chore/repo-cleanup`)
- `refactor/<영역>` — 리팩토링

### 커밋 메시지 — Conventional Commits

```
<type>(<scope>): <summary>

[body]
```

- type: feat, fix, chore, docs, refactor, test
- scope (선택): 영향 영역 (예: `ur5_arm_driver`, `safety_guard`, `experiments`)
- 예시:
  - `feat(ur5_arm_driver): implement UR5Arm via ur_rtde + ROS2 srv handlers`
  - `fix(node): check moveL return value and getSafetyMode()`
  - `docs(src): add package layout guide`

## 4. MR (Merge Request) 절차

1. feature/* 또는 fix/* 브랜치에서 작업
2. develop 대상으로 MR 생성
   URL 패턴: `https://lab.ssafy.com/s14-final/S14P31S303/-/merge_requests/new?merge_request[source_branch]=<브랜치명>&merge_request[target_branch]=develop`
3. MR 본문에 변경 요약 + 테스트 결과
4. **머지 후 source 브랜치 삭제 체크**
5. 다른 팀원은 `git checkout develop && git pull && git merge develop`으로 자기 브랜치에 반영

### main 브랜치
Phase 1 시연 완료 시점에 develop을 main으로 머지. 평소엔 직접 push 금지 (protected).

## 5. 코드 스타일

- Python: PEP 8, 4-space 들여쓰기
- ROS2 노드: 표준 ament_python 레이아웃 (`package.xml`, `setup.py`, `resource/`)
- 단위 정책: ABC·driver 내부는 SI(m/rad/N), srv/msg는 mm/deg/N. 변환은 srv 핸들러. 상세는 `ARCHITECTURE.md` §2.1.
- Legacy 코드(`omni_kit/legacy/`) 수정·이동·삭제 금지. `COLCON_IGNORE`로 격리되어 있으며 학습 코드 레퍼런스 보관 목적.

## 6. 외부 ROS2 의존성 추가

새 외부 ROS2 패키지(예: `ur_robot_driver`, `realsense_ros`)를 빌드에 포함하려면:

1. `omni_kit/dependencies.repos`에 항목 추가
2. vcs import 받기:
   ```bash
   cd omni_kit
   vcs import src/external < dependencies.repos
   bash ../scripts/setup/post_vcs_import.sh    # ← T-06 패치 (OnRobot URCap 공존)
   ```
   (`vcs` 명령은 `python3-vcstool` 패키지. 없으면 `sudo apt install python3-vcstool`)
   `post_vcs_import.sh`는 UR Driver RTDE recipe에서 OnRobot URCap과 충돌하는 두 줄을
   제거한다(idempotent). 상세: [`scripts/setup/README.md`](./scripts/setup/README.md).
3. `colcon build --symlink-install`로 빌드 검증
4. MR 본문에 추가 의존성 명시

외부 패키지는 `omni_kit/src/external/`에 격리되며 git에 추적되지 않음 (`.gitignore` blacklist 패턴).

## 7. AI 어시스턴트에게

- **영역별 자율성 존중**: 다른 영역 담당자가 내린 결정을 다른 영역에 강제로 옮겨 적용하지 마세요. 영역 내부의 코드 스타일·라이브러리 선택·파일 분할은 그 영역 담당자의 판단입니다.
- **인터페이스(`voice_robot_interfaces`)·ABC(`robot_arm_base`) 임의 수정 금지**: 필요 시 변경 제안을 MR로 제시하고 영향 범위를 명시하세요.
- **단위 변환은 srv 핸들러에서만**: ABC와 driver 내부는 SI(m/rad/N). srv/msg는 mm/deg/N. 자세한 규칙은 `ARCHITECTURE.md` §2.1.
- **Legacy 코드 수정 금지**: `omni_kit/legacy/`는 검증된 학습 코드의 레퍼런스 보관용.
- **`private/` 디렉토리는 다른 사용자 환경엔 없을 수 있음**: 그곳의 파일을 코드에서 참조·가정하지 마세요.
- **개인 작업 일지·세션 부트스트랩을 git에 push하지 마세요**: 그런 파일은 `private/`에 둡니다.
