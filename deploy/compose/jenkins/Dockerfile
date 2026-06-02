# Omni-Kit Jenkins 커스텀 이미지
#
# 기본 jenkins/jenkins:lts-jdk21 위에 빌드/배포에 필요한 도구를 추가:
#   - rsync                  : Sync deploy assets stage (deploy/ → /opt/omnikit/)
#   - docker-ce-cli          : 호스트 dockerd 와 대화 (build/push/deploy/exec)
#   - docker-compose-plugin  : `docker compose` v2 명령 (deploy.sh 가 사용)
#
# 호스트 docker 데몬은 /var/run/docker.sock 마운트로 사용하므로
# 컨테이너 안에는 클라이언트(CLI)만 깔면 충분 (DooD = Docker out of Docker).

FROM jenkins/jenkins:lts-jdk21

USER root

# 1) 의존성 + rsync 먼저
# 2) Docker 공식 GPG 키 + apt 저장소 추가
# 3) docker-ce-cli + compose-plugin 설치
# 4) apt 캐시 제거 (이미지 크기 절감)
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        ca-certificates curl gnupg rsync; \
    install -m 0755 -d /etc/apt/keyrings; \
    curl -fsSL https://download.docker.com/linux/debian/gpg \
        -o /etc/apt/keyrings/docker.asc; \
    chmod a+r /etc/apt/keyrings/docker.asc; \
    DEBIAN_CODENAME=$(. /etc/os-release && echo "$VERSION_CODENAME"); \
    ARCH=$(dpkg --print-architecture); \
    echo "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian ${DEBIAN_CODENAME} stable" \
        > /etc/apt/sources.list.d/docker.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        docker-ce-cli docker-compose-plugin; \
    rm -rf /var/lib/apt/lists/*

# 보안: 평소 운영은 jenkins 사용자로. docker.sock 그룹 권한은
# compose 파일에서 user: root 로 떠있어서 어차피 root 로 돌고 있음.
# (root → jenkins 환원이 필요해지면 사용자로 전환 가능)
USER jenkins
