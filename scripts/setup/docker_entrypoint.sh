#!/usr/bin/env bash
# Docker entrypoint — ROS2 환경 source overlay 흐름.
#
# 흐름 (overlay 순서):
#   1. /opt/ros/humble/setup.bash               — ROS2 Humble base (image)
#   2. /opt/voice_robot_ws/omni_kit/install/    — 외부 ROS2 패키지 build 산출물 (image)
#   3. /workspace/omni_kit/install/             — 우리 코드 build 산출물 (host bind-mount, 진입 후 colcon build로 생성)
#
# 컨테이너 진입 후 첫 빌드 가이드:
#   cd /workspace/omni_kit && colcon build --symlink-install
#   source install/setup.bash
#   ros2 launch ur5_voice_app phase1_mvp.launch.py

set -e

# 1. ROS2 base
source /opt/ros/humble/setup.bash

# 2. image-baked 외부 패키지 (UR Driver + OnRobot driver 등 vcs import 결과)
if [ -f /opt/voice_robot_ws/omni_kit/install/setup.bash ]; then
  source /opt/voice_robot_ws/omni_kit/install/setup.bash
fi

# 3. host bind-mount 우리 코드 (진입 후 colcon build로 생성됨 — 없으면 skip)
if [ -f /workspace/omni_kit/install/setup.bash ]; then
  source /workspace/omni_kit/install/setup.bash
fi

exec "$@"
