# Legacy Code (시뮬레이션 검증용)

이 디렉토리의 코드는 Phase 1 MVP 본 구현 **이전**, 시뮬레이션 환경에서
UR5/TM30s 기본 제어를 검증하기 위해 작성된 학습용 테스트 코드다.

## 보관 사유
- 새 아키텍처(`src/`의 RobotArm 추상 + ur_rtde 기반)와 설계 철학이 다름
- 토픽명·joint 순서·dashboard 호출 패턴 등은 신규 구현 시 **레퍼런스**로 참고
- 동작이 검증된 코드이므로 디버깅 시 비교 베이스로 유용

## 빌드 제외
`omni_kit/legacy/`는 `COLCON_IGNORE` 파일을 통해 colcon 디스커버리에서 제외된다.
`colcon`은 기본적으로 `--base-paths`(기본값: CWD)에서 재귀 스캔하므로
`src/` 외부에 있다는 사실만으로는 자동 격리되지 않는다.
실행이 필요하면 별도 워크스페이스로 옮겨서 빌드.

## 새 아키텍처와의 매핑

| Legacy 파일 | 새 아키텍처에서 흡수될 위치 | 흡수 시점 |
|---|---|---|
| `tm30s_control_py/joint_reader.py` | `src/robots/tm30s/tm30s_arm_driver/` 내부에서 `RobotArm.get_joint_state()` 메서드로 흡수 | 다음 세션 |
| `tm30s_control_py/trajectory_sender.py` | `src/robots/tm30s/tm30s_arm_driver/` 내부에서 `RobotArm.move_joint()`/`move_to_pose()` 메서드로 흡수 | 다음 세션 |
| `ur5_control_py/joint_reader.py` | `src/robots/ur5/ur5_arm_driver/` 내부에서 `RobotArm.get_joint_state()` 메서드로 흡수 | 다음 세션 |
| `ur5_control_py/trajectory_sender.py` | `src/robots/ur5/ur5_arm_driver/`에서 `ur_rtde` 기반으로 재작성 (legacy의 `/scaled_joint_trajectory_controller/...` 토픽 패턴은 참고만) | 다음 세션 |
| `ur5_control_py/dashboard_client.py` | `src/robots/ur5/ur5_arm_driver/dashboard_client.py`로 흡수 (UR Dashboard 29999 호출은 그대로 유효) | 다음 세션 |

## 알려진 의존성 이슈

- `tm30s_control_py`의 `package.xml`은 `tm_msgs`에 의존. 현재 시스템에 `tm_msgs`가
  설치되어 있지 않다 (확인 시점: 2026-04-27).
- 본 디렉토리는 colcon 빌드 대상이 아니므로 즉시 영향 없음.
- 다음 세션에서 TM30s 본 구현 시 `tm_msgs` 설치 또는 대체 필요. 사용자가 별도 처리.

## 정리 시점
Phase 1 MVP 종료(2026-04-30) 후 신규 구현이 안정화되면 본 디렉토리 삭제 검토.
삭제 전 git 태그(`legacy-archive`)로 시점 보존.
