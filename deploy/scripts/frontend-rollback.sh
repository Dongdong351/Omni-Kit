#!/usr/bin/env bash
# Frontend 롤백 — 이전 색상 디렉토리로 current 심볼릭 링크 복원.
#
# 사용: frontend-rollback.sh
#
# 동작:
#   1) 현재 active 색상의 반대편 디렉토리가 존재하는지 확인
#   2) 존재하면 'current' 심볼릭 링크를 그쪽으로 atomic 교체
#   3) current-color 값도 갱신
#
# atomic 보장 — frontend-deploy.sh 와 동일 패턴 (mv -T).

set -euo pipefail

OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"
APPS_DIR="${OMNIKIT_HOME}/apps/frontend"
FRONTEND_ROOT="${OMNIKIT_HOME}/frontend"

CURRENT_COLOR=$(cat "${APPS_DIR}/current-color" 2>/dev/null || echo "")
if [[ -z "${CURRENT_COLOR}" ]]; then
  echo "[frontend-rollback] current-color 파일이 없어 롤백 대상 없음 — 첫 배포 직전 상태로 보임"
  exit 0
fi

if [[ "${CURRENT_COLOR}" == "blue" ]]; then
  PREV_COLOR="green"
else
  PREV_COLOR="blue"
fi

PREV_DIR="${FRONTEND_ROOT}/${PREV_COLOR}"
if [[ ! -d "${PREV_DIR}" ]] || [[ -z "$(ls -A ${PREV_DIR} 2>/dev/null)" ]]; then
  echo "[frontend-rollback] 이전 색상 디렉토리(${PREV_DIR}) 가 비어있어 롤백 불가 (첫 배포일 가능성)"
  exit 0
fi

echo "[frontend-rollback] ${CURRENT_COLOR} → ${PREV_COLOR}"

ln -sfnT "${PREV_DIR}" "${FRONTEND_ROOT}/current.tmp"
mv -T "${FRONTEND_ROOT}/current.tmp" "${FRONTEND_ROOT}/current"

echo "${PREV_COLOR}" > "${APPS_DIR}/current-color"

echo "[frontend-rollback] OK. current → ${PREV_COLOR}"
