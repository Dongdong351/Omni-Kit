#!/usr/bin/env bash
# NGINX upstream을 새 색상으로 전환하고 reload.
# 실행: switch-active.sh <service> <color>

set -euo pipefail

SERVICE="${1:?service is required (spring|ai-agent)}"
COLOR="${2:?color is required (blue|green)}"
OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"

case "${SERVICE}" in
  spring)   PORT=8080 ;;
  ai-agent) PORT=8001 ;;
  *) echo "unknown service: ${SERVICE}" >&2; exit 2 ;;
esac

case "${COLOR}" in
  blue|green) ;;
  *) echo "unknown color: ${COLOR}" >&2; exit 2 ;;
esac

UPSTREAM_FILE="${OMNIKIT_HOME}/nginx/upstream/${SERVICE}-active.conf"
NEW_LINE="server ${SERVICE}-${COLOR}:${PORT};"

# 백업
TS=$(date +%Y%m%d-%H%M%S)
cp "${UPSTREAM_FILE}" "${OMNIKIT_HOME}/backups/nginx/${SERVICE}-active-${TS}.conf"

# 교체
echo "${NEW_LINE}" > "${UPSTREAM_FILE}"

# 검증 + reload
docker exec nginx nginx -t
docker exec nginx nginx -s reload

echo "[switch] ${SERVICE} → ${COLOR} (${NEW_LINE})"
