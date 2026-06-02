#!/usr/bin/env bash
# 사용 중이지 않은 옛 이미지/컨테이너 정리.
# 실행: cleanup-old-images.sh

set -euo pipefail

OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"

# 1. 종료된 컨테이너 (Blue/Green 전환 후 남은 구 색상 컨테이너 포함)
docker container prune -f

# 2. 어디서도 참조되지 않는 dangling 이미지
docker image prune -f

# 3. 7일 이상 미사용 이미지 (안전하게 가려서)
docker image prune -af --filter "until=168h"

# 4. 미사용 볼륨 (주의: data 볼륨이 named라 prune되지 않지만 혹시 모를 dangling)
# docker volume prune -f   # 운영 데이터 위험. 수동 확인 후 주석 해제.

echo "[cleanup] done. disk:"
df -h "${OMNIKIT_HOME}" | awk 'NR<=2'
