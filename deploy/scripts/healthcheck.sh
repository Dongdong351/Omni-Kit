#!/usr/bin/env bash
# 컨테이너의 docker healthcheck가 healthy 될 때까지 대기.
# 실행: healthcheck.sh <container_name> [timeout_seconds]

set -euo pipefail

CONTAINER="${1:?container name is required}"
TIMEOUT="${2:-180}"
INTERVAL=5
ELAPSED=0

echo "[health] waiting for ${CONTAINER} (timeout=${TIMEOUT}s)..."

while (( ELAPSED < TIMEOUT )); do
  STATUS=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' "${CONTAINER}" 2>/dev/null || echo missing)

  case "${STATUS}" in
    healthy)
      echo "[health] ${CONTAINER} healthy (after ${ELAPSED}s)"
      exit 0
      ;;
    unhealthy)
      echo "[health] ${CONTAINER} UNHEALTHY" >&2
      docker logs --tail 50 "${CONTAINER}" >&2 || true
      exit 1
      ;;
    starting|no-healthcheck|missing)
      ;;
    *)
      echo "[health] unexpected status: ${STATUS}" >&2
      ;;
  esac

  sleep "${INTERVAL}"
  ELAPSED=$(( ELAPSED + INTERVAL ))
done

echo "[health] timeout: ${CONTAINER} did not become healthy in ${TIMEOUT}s" >&2
docker logs --tail 50 "${CONTAINER}" >&2 || true
exit 1
