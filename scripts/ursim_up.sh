#!/bin/bash
# URSim CB3 ur5 띄우기 wrapper.
#
# Why: ur_client_library의 start_ursim.sh는 -u/-p 옵션 없이는 URCap/programs 마운트
# fallback이 작동 안 함 (help는 fallback 한다고 적혀있으나 실제로는 마운트 0개).
# 마운트 없으면 PolyScope이 부팅 시 External Control URCap 자동 install 안 함 →
# 매번 GUI로 수동 install 시도하다 잃어버림 → 시연 직전에 또 깨짐.
#
# 이 wrapper는:
#   1) URCap 디렉토리 + programs 디렉토리 보장 (없으면 mkdir)
#   2) externalcontrol-1.0.5.urcap이 없으면 GitHub release에서 자동 다운로드 (.urcap 확장자)
#   3) start_ursim.sh를 -u/-p 명시해서 호출
#
# 사용: ./ursim_up.sh           — 기본 (ur5, PolyScope 3.14.3, detached)
#       ./ursim_up.sh -v 3.15.8 — version override
#       ./ursim_up.sh -m ur5e   — model override
#
# 추가 인자는 start_ursim.sh로 그대로 forward.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
START_URSIM="$SCRIPT_DIR/start_ursim.sh"

# CB3 (UR5/3/10) 기본. e-series 쓰려면 PERSISTENT_BASE 디렉토리만 e-series로 바꾸면 됨.
PERSISTENT_BASE="${HOME}/.ursim"
ROBOT_SERIES="cb3"
ROBOT_MODEL="ur5"
URSIM_VERSION="3.14.3"

URCAP_DIR="${PERSISTENT_BASE}/${ROBOT_SERIES}/urcaps"
PROGRAM_DIR="${PERSISTENT_BASE}/${ROBOT_SERIES}/${ROBOT_MODEL}/programs"
URCAP_VERSION="1.0.5"
URCAP_FILE="${URCAP_DIR}/externalcontrol-${URCAP_VERSION}.urcap"
URCAP_URL="https://github.com/UniversalRobots/Universal_Robots_ExternalControl_URCap/releases/download/v${URCAP_VERSION}/externalcontrol-${URCAP_VERSION}.urcap"

mkdir -p "$URCAP_DIR" "$PROGRAM_DIR"

if [ ! -f "$URCAP_FILE" ]; then
  echo "[ursim_up] downloading externalcontrol-${URCAP_VERSION}.urcap ..."
  curl -fsSL -o "$URCAP_FILE" "$URCAP_URL"
  echo "[ursim_up] saved to $URCAP_FILE"
fi

# .jar 변형이 있으면 정리 (PolyScope이 .urcap만 받으므로 혼동 방지)
rm -f "${URCAP_DIR}/externalcontrol-${URCAP_VERSION}.jar"

if [ ! -x "$START_URSIM" ]; then
  echo "[ursim_up] start_ursim.sh not found or not executable: $START_URSIM" >&2
  exit 1
fi

echo "[ursim_up] starting URSim ($ROBOT_MODEL, PolyScope $URSIM_VERSION) ..."
echo "[ursim_up]   urcaps : $URCAP_DIR  ->  /urcaps"
echo "[ursim_up]   programs: $PROGRAM_DIR  ->  /ursim/programs"

exec "$START_URSIM" \
  -m "$ROBOT_MODEL" \
  -v "$URSIM_VERSION" \
  -u "$URCAP_DIR" \
  -p "$PROGRAM_DIR" \
  -d \
  "$@"
