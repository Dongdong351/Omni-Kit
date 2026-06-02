#!/bin/bash
# post_vcs_import.sh
# vcs import 직후 외부 패키지에 우리 환경 특화 패치를 적용한다.
#
# 외부 코드 불변 원칙 (D-15·D-18·D-19 정합 — 본인 노트 D-33 후보):
#   외부 vcs import 패키지의 직접 수정은 라이선스 격리 + 영역 자율성 의도 훼손.
#   본 스크립트의 sed 패치는 매우 제한적인 안전망 — 빌드/시연 통과 흐름이
#   외부 본문 직접 수정 외 path가 부재한 시점 (T-06 IO 자원 충돌 등)에만 사용.
#   rosdep / colcon 단계의 함정은 --skip-keys / --packages-skip 등 우회 옵션
#   먼저 검토. sed 패치는 마지막 수단.
#
# 패치 cluster:
#   T-06 — UR Driver RTDE recipe와 OnRobot URCap의 tool_digital_output IO 자원
#          충돌 (PolyScope protective stop) — 빌드 통과 후 시연 시점 함정
#          = sed 패치 외 path 부재. 외부 본문 직접 수정 영구 fix.
#
# 모든 패치 idempotent — 다른 팀원 PC에서 두 번 박아도 안전.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
EXTERNAL="$WORKSPACE_ROOT/omni_kit/src/external"

# ---------------------------------------------------------------------------
# T-06: UR Driver의 RTDE recipe와 OnRobot URCap이 tool_digital_output IO 핀을
# 동시 점유 시 PolyScope가 protective stop. 두 줄 제거로 RTDE 측 양보.
# (D-03: 그리퍼 메인 통신은 Modbus TCP 직접, URCap은 백업)
#
# 본 함정은 --skip-keys 등 ROS2 표준 우회 옵션이 부재 = 외부 본문 직접 수정만
# path. 라이선스 격리 의도 위반 검토 결과 — UR Driver는 BSD 3-Clause = 수정 자유
# 정합. Dobot V4 SDK는 LICENSE 부재 = 직접 수정 X 정합.
# ---------------------------------------------------------------------------
RECIPE="$EXTERNAL/Universal_Robots_ROS2_Driver/ur_robot_driver/resources/rtde_input_recipe.txt"

if [ ! -f "$RECIPE" ]; then
  echo "[ERROR] $RECIPE not found"
  echo "        vcs import를 먼저 실행했나요?"
  echo "          cd omni_kit && vcs import src/external < dependencies.repos"
  exit 1
fi

if grep -q '^tool_digital_output_mask$' "$RECIPE" || grep -q '^tool_digital_output$' "$RECIPE"; then
  sed -i '/^tool_digital_output_mask$/d; /^tool_digital_output$/d' "$RECIPE"
  echo "[OK] Patched $RECIPE"
  echo "     Removed: tool_digital_output_mask, tool_digital_output (T-06)"
else
  echo "[OK] $RECIPE already patched (T-06 idempotent)"
fi
