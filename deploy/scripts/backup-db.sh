#!/usr/bin/env bash
# PostgreSQL 백업. cron 등록 권장 (예: 매일 03:00).
# 실행: backup-db.sh

set -euo pipefail

OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"
BACKUP_DIR="${OMNIKIT_HOME}/backups/postgres"
TS=$(date +%Y%m%d-%H%M%S)
DUMP_FILE="${BACKUP_DIR}/omnikit-${TS}.sql.gz"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"

# 자격증명은 postgres.env 에서. POSTGRES_USER, POSTGRES_DB 사용.
set -a
. "${OMNIKIT_HOME}/env/postgres.env"
set +a

docker exec -e PGPASSWORD="${POSTGRES_PASSWORD}" postgres \
  pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --no-owner --clean --if-exists \
  | gzip > "${DUMP_FILE}"

echo "[backup] wrote ${DUMP_FILE} ($(du -h "${DUMP_FILE}" | cut -f1))"

# 보관 기간 지난 백업 정리
find "${BACKUP_DIR}" -name 'omnikit-*.sql.gz' -mtime +"${RETENTION_DAYS}" -print -delete
