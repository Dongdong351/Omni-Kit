#!/usr/bin/env bash
# 단일 서비스 Blue/Green 배포.
# 실행: deploy.sh <service> <image_tag>
#   service: spring | ai-agent
#   image_tag: 빌드된 immutable 태그 (예: 20260422-153000-a1b2c3d)
#
# Jenkins 파이프라인이 빌드/푸시 직후 호출. 현재 활성 색상의 반대편을 띄우고,
# 헬스체크 통과 시 NGINX upstream 전환 + apps/<svc>/current-color 갱신.

set -euo pipefail

SERVICE="${1:?service is required (spring|ai-agent)}"
IMAGE_TAG="${2:?image tag is required}"
OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"
SCRIPTS_DIR="${OMNIKIT_HOME}/scripts"
COMPOSE_DIR="${OMNIKIT_HOME}/compose"
LOG_DIR="${OMNIKIT_HOME}/logs/deploy"
TS=$(date +%Y%m%d-%H%M%S)
LOG_FILE="${LOG_DIR}/deploy-${SERVICE}-${TS}.log"

mkdir -p "${LOG_DIR}"
exec > >(tee -a "${LOG_FILE}") 2>&1

echo "[deploy] service=${SERVICE} tag=${IMAGE_TAG}"

case "${SERVICE}" in
  spring|ai-agent) ;;
  *) echo "[deploy] unknown service: ${SERVICE}" >&2; exit 2 ;;
esac

# 현재 활성 색상 → 반대 색상 결정
CURRENT_COLOR=$(cat "${OMNIKIT_HOME}/apps/${SERVICE}/current-color")
if [[ "${CURRENT_COLOR}" == "blue" ]]; then
  TARGET_COLOR="green"
else
  TARGET_COLOR="blue"
fi
echo "[deploy] current=${CURRENT_COLOR} target=${TARGET_COLOR}"

# 환경변수 로드 (REGISTRY 등)
set -a
. "${OMNIKIT_HOME}/env/common.env"
set +a

# 이미지 태그 환경변수 — 해당 서비스만 새 태그, 나머지는 현재 활성 컨테이너의 태그 유지
case "${SERVICE}" in
  spring)   export SPRING_IMAGE_TAG="${IMAGE_TAG}" ;;
  ai-agent) export AI_AGENT_IMAGE_TAG="${IMAGE_TAG}" ;;
esac

# 동시 운영을 위해 다른 서비스의 태그도 채워야 compose가 변수 미정의로 실패 안 함.
: "${SPRING_IMAGE_TAG:=$(docker inspect -f '{{index .Config.Image}}' "spring-${CURRENT_COLOR}" 2>/dev/null | awk -F: '{print $NF}' || echo latest)}"
: "${AI_AGENT_IMAGE_TAG:=$(docker inspect -f '{{index .Config.Image}}' "ai-agent-${CURRENT_COLOR}" 2>/dev/null | awk -F: '{print $NF}' || echo latest)}"
export SPRING_IMAGE_TAG AI_AGENT_IMAGE_TAG

# 반대 색상 컨테이너 up (해당 서비스만)
# Registry 미사용 — Jenkins 가 같은 호스트 dockerd 에 이미지를 빌드해 둔 상태이므로 pull 단계 없음.
COMPOSE_FILE="${COMPOSE_DIR}/docker-compose.${TARGET_COLOR}.yml"
CONTAINER="${SERVICE}-${TARGET_COLOR}"

echo "[deploy] starting ${CONTAINER}..."
docker compose -f "${COMPOSE_FILE}" up -d --no-deps "${CONTAINER}"

# 헬스체크 (도커 healthcheck status가 healthy 될 때까지 대기)
"${SCRIPTS_DIR}/healthcheck.sh" "${CONTAINER}"

# NGINX upstream 전환
"${SCRIPTS_DIR}/switch-active.sh" "${SERVICE}" "${TARGET_COLOR}"

# 활성 색상 갱신 + 릴리스 기록
echo "${TARGET_COLOR}" > "${OMNIKIT_HOME}/apps/${SERVICE}/current-color"
RELEASE_FILE="${OMNIKIT_HOME}/apps/${SERVICE}/releases/${TS}.txt"
{
  echo "service=${SERVICE}"
  echo "image_tag=${IMAGE_TAG}"
  echo "color=${TARGET_COLOR}"
  echo "deployed_at=${TS}"
  echo "deployed_by=${BUILD_USER:-jenkins}"
} > "${RELEASE_FILE}"
echo "[deploy] release recorded: ${RELEASE_FILE}"

echo "[deploy] OK. ${SERVICE} ${CURRENT_COLOR} → ${TARGET_COLOR}"
echo "[deploy] 구 색상 컨테이너(${SERVICE}-${CURRENT_COLOR})는 즉시 종료하지 않음. 이상 없을 시 cleanup-old-images.sh 로 정리."
