#!/usr/bin/env bash
# Frontend 정적 파일 atomic 배포.
# 사용: frontend-deploy.sh <image_tag>
#
# 흐름:
#   1) docker build 로 만든 omnikit/frontend:<tag> 이미지에서 dist 추출
#   2) /opt/omnikit/frontend/<color>/ 에 복사 (현재 색상의 반대편)
#   3) /opt/omnikit/frontend/current 심볼릭 링크 atomic 교체
#   4) 활성 색상 + 릴리스 이력 갱신
#
# 핵심 — frontend 는 컨테이너로 띄우지 않음. nginx 가 /deploy/frontend/current 를
# document root 로 바라보고 있어, 심볼릭 링크가 가리키는 디렉토리만 바꾸면 트래픽 자동 전환.
# nginx reload 불필요(open file handle 새 요청부터 새 디렉토리 사용).
#
# atomic 의미 — `mv -T` 는 원자적 rename 시스템 콜. 요청이 폭주하는 도중에도
# nginx 가 항상 일관된 디렉토리를 봄(옛 것 또는 새 것, 그 사이 상태는 없음).

set -euo pipefail

IMAGE_TAG="${1:?image tag is required}"
OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"
IMAGE_NAMESPACE="${IMAGE_NAMESPACE:-omnikit}"

APPS_DIR="${OMNIKIT_HOME}/apps/frontend"
FRONTEND_ROOT="${OMNIKIT_HOME}/frontend"
LOG_DIR="${OMNIKIT_HOME}/logs/deploy"
TS=$(date +%Y%m%d-%H%M%S)
LOG_FILE="${LOG_DIR}/deploy-frontend-${TS}.log"

mkdir -p "${LOG_DIR}" "${APPS_DIR}/releases" "${FRONTEND_ROOT}"
exec > >(tee -a "${LOG_FILE}") 2>&1

echo "[frontend-deploy] tag=${IMAGE_TAG}"

# 현재 색상 → 반대 색상
CURRENT_COLOR=$(cat "${APPS_DIR}/current-color" 2>/dev/null || echo "blue")
if [[ "${CURRENT_COLOR}" == "blue" ]]; then
  TARGET_COLOR="green"
else
  TARGET_COLOR="blue"
fi
echo "[frontend-deploy] current=${CURRENT_COLOR} target=${TARGET_COLOR}"

# 빌드된 이미지에서 /dist 추출 — 임시 컨테이너 만들고 docker cp
IMG="${IMAGE_NAMESPACE}/frontend:${IMAGE_TAG}"
TMP_CONTAINER="frontend-extract-$$-${TS}"
TARGET_DIR="${FRONTEND_ROOT}/${TARGET_COLOR}"

echo "[frontend-deploy] extracting dist from ${IMG}"
mkdir -p "${TARGET_DIR}"
# 추출 직전 비우기 — 옛 빌드 잔재 제거
find "${TARGET_DIR}" -mindepth 1 -delete 2>/dev/null || true

docker create --name "${TMP_CONTAINER}" "${IMG}" >/dev/null
trap "docker rm -f ${TMP_CONTAINER} >/dev/null 2>&1 || true" EXIT
docker cp "${TMP_CONTAINER}:/dist/." "${TARGET_DIR}/"

# 권한 정리(웹 서버 읽기)
chmod -R a+rX "${TARGET_DIR}"

# atomic 심볼릭 링크 교체
echo "[frontend-deploy] swapping symlink current → ${TARGET_COLOR}"
ln -sfnT "${TARGET_COLOR}" "${FRONTEND_ROOT}/current.tmp"
mv -T "${FRONTEND_ROOT}/current.tmp" "${FRONTEND_ROOT}/current"

# 활성 색상 갱신 + 릴리스 기록
echo "${TARGET_COLOR}" > "${APPS_DIR}/current-color"
{
  echo "service=frontend"
  echo "image_tag=${IMAGE_TAG}"
  echo "color=${TARGET_COLOR}"
  echo "deployed_at=${TS}"
  echo "deployed_by=${BUILD_USER:-jenkins}"
} > "${APPS_DIR}/releases/${TS}.txt"

echo "[frontend-deploy] OK. ${CURRENT_COLOR} → ${TARGET_COLOR}, tag=${IMAGE_TAG}"
echo "[frontend-deploy] 옛 색상 디렉토리(${FRONTEND_ROOT}/${CURRENT_COLOR}) 는 즉시 삭제하지 않음. 롤백/검증 후 cleanup."
