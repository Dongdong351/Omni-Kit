#!/usr/bin/env bash
# 활성 색상을 직전 색상으로 되돌림.
# 실행: rollback.sh <service>
# (단순히 NGINX upstream만 되돌리고 current-color도 되돌림. 컨테이너는 그대로 두 벌 살아있어야 함.)

set -euo pipefail

SERVICE="${1:?service is required (spring|ai-agent)}"
OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"
SCRIPTS_DIR="${OMNIKIT_HOME}/scripts"

CURRENT_COLOR=$(cat "${OMNIKIT_HOME}/apps/${SERVICE}/current-color")
if [[ "${CURRENT_COLOR}" == "blue" ]]; then
  PREV_COLOR="green"
else
  PREV_COLOR="blue"
fi

# 이전 색상 컨테이너가 살아있는지 확인
if ! docker ps --format '{{.Names}}' | grep -q "^${SERVICE}-${PREV_COLOR}$"; then
  echo "[rollback] previous container ${SERVICE}-${PREV_COLOR} is not running. Cannot rollback safely." >&2
  exit 1
fi

# upstream 전환
"${SCRIPTS_DIR}/switch-active.sh" "${SERVICE}" "${PREV_COLOR}"

# current-color 되돌림
echo "${PREV_COLOR}" > "${OMNIKIT_HOME}/apps/${SERVICE}/current-color"

# 롤백 기록
TS=$(date +%Y%m%d-%H%M%S)
{
  echo "service=${SERVICE}"
  echo "rolled_back_from=${CURRENT_COLOR}"
  echo "rolled_back_to=${PREV_COLOR}"
  echo "at=${TS}"
} >> "${OMNIKIT_HOME}/logs/deploy/rollback-${TS}.log"

echo "[rollback] OK. ${SERVICE} ${CURRENT_COLOR} → ${PREV_COLOR}"
