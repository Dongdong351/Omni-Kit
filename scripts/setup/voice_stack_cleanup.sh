#!/usr/bin/env bash
# Voice stack cleanup — DDS graph + process + shm cache 정리
# 시연 / 검증 진입 전 본인이 박는 명령
# 관련: T-12 (voice_stack\.launch 2 instance) / D-25 (DDS graph self-check 패턴)

set -e

echo "[cleanup] 1/4 — process kill"
pkill -9 -f 'voice_stack\.launch|llm_agent_node|tts_node|stt_node|audio_stub' || true

echo "[cleanup] 2/4 — ros2 daemon stop"
ros2 daemon stop || true

echo "[cleanup] 3/4 — fastrtps shm cache 삭제"
rm -f /dev/shm/fastrtps_* /dev/shm/sem.fastrtps_* || true

echo "[cleanup] 4/4 — ros2 daemon restart"
sleep 1
ros2 daemon start

echo "[cleanup] ✅ done"