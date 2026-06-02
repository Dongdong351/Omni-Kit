# syntax=docker/dockerfile:1.6
# Phase 1.5-β voice 컨테이너 image — Phase 1 MVP 시연 흐름 환경 의존성 0 진입 목표.
#
# 흐름 (4 layer):
#   Layer 1 — apt: ROS 2 Humble + libportaudio2 + 빌드 도구 (cmake / colcon / vcstool / rosdep)
#   Layer 2 — pip: omni_kit/requirements.txt 본문 (faster-whisper / ur_rtde / pymodbus / edge-tts / anthropic 등)
#   Layer 3 — 외부 ROS2: vcs import omni_kit/dependencies.repos + scripts/setup/post_vcs_import.sh (T-06 패치) + rosdep install
#   Layer 4 — colcon build: 외부 ROS2 패키지만 image에 굽음 (우리 패키지는 진입 후 host bind-mount에서 build — live dev 정합)
#
# 진입 시점 환경 변수:
#   GMS_KEY                  (필수, .env)
#   GMS_BASE_URL             (default: https://gms.ssafy.io/gmsapi/api.anthropic.com)
#   GMS_MODEL                (default: claude-sonnet-4-5-20250929)
#   VOICE_ROBOT_PROFILE      (default: ssafy — 4-tier yaml 흐름 2번 우선순위)
#   VOICE_ROBOT_CONFIG_DIR   (default: /workspace/omni_kit/config/network — Q15 함정 안전망)
#   ROS_DOMAIN_ID            (default: 0 — host network 동일 LAN 충돌 시 override)
#   REALSENSE_BRIDGE_CONFIG  (default: /workspace/omni_kit/config/network/realsense_bridge.yaml)
#   LLM_AGENT_MOCK_DRIVER    (default: false)
#
# 모델 캐시 / 코드 / .env volume mount는 docker-compose.voice.yml 참조.

# Base — default = CUDA 12.6.3-cudnn 박는 흐름 정합:
#   faster-whisper 1.2.1 + CT2 4.7.1 wheel = CUDA 12 cuBLAS + cuDNN 의존
#   (CUDA 13 base = libcublas.so.12 미박힘 → STT transcribe 진입 시점 함정)
#   host NVIDIA Driver 580.x = CUDA 12 + 13 forward compatibility = host 무관
#   Phase 1.5+ CT2 5.x (CUDA 13 지원) 진입 시점 base swap 자유
#
# CPU-only build (GPU 없는 EC2 / 동료 PC):
#   docker build --build-arg BASE_IMAGE=ubuntu:22.04 -t voice_robot:cpu .
#   STT 측 device=cpu / compute_type=int8 는 docker-compose.voice.cpu.yml의
#   STT_* env 가 stt_node declare 시점 override 처리.
ARG BASE_IMAGE=nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04
FROM ${BASE_IMAGE}

ARG DEBIAN_FRONTEND=noninteractive
ARG LIBREALSENSE_VERSION=2.57.7

# ---- Locale (ko_KR + en_US UTF-8) ----
RUN apt-get update \
    && apt-get install -y --no-install-recommends locales \
    && locale-gen en_US.UTF-8 ko_KR.UTF-8 \
    && update-locale LANG=ko_KR.UTF-8 LC_ALL=ko_KR.UTF-8 \
    && rm -rf /var/lib/apt/lists/*

ENV LANG=ko_KR.UTF-8 \
    LC_ALL=ko_KR.UTF-8 \
    ROS_DISTRO=humble

# ---- Layer 1a — ROS2 apt repo + key (signed-by 표준 흐름) ----
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       curl ca-certificates gnupg lsb-release software-properties-common \
    && add-apt-repository universe \
    && curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
       -o /usr/share/keyrings/ros-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://packages.ros.org/ros2/ubuntu $(lsb_release -cs) main" \
       > /etc/apt/sources.list.d/ros2.list \
    && rm -rf /var/lib/apt/lists/*

# ---- Layer 1b — ROS2 Humble + 빌드 도구 + 오디오 (T-07 libportaudio2) + RViz + Pilz ----
# RViz는 phase1_mvp.launch.py가 ur_control launch_rviz=true로 spawn — image에 binary 박혀 있어야 launch failure 회피.
# GUI 자체는 X11 passthrough(README 옵션)가 있어야만 뜸 — 시연 흐름은 GUI 무관.
# Pilz는 ur5_ext_control이 deterministic PTP/LIN을 위해 사용 — ur_moveit_config 기본은 OMPL만이라 명시 설치.
# rosdep만으론 잡지 못함 (host bind-mount 흐름이라 우리 package.xml은 image build 시점 미가시).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ros-humble-ros-base \
       ros-humble-rviz2 \
       ros-humble-pilz-industrial-motion-planner \
       ros-humble-pcl-conversions \
       ros-humble-pcl-ros \
       ros-humble-sensor-msgs-py \
       ros-humble-tf2-ros \
       python3-colcon-common-extensions \
       python3-vcstool \
       python3-rosdep \
       python3-argcomplete \
       bash-completion \
       python3-pip \
       build-essential \
       cmake \
       git \
       libpcl-dev \
       libyaml-cpp-dev \
       libportaudio2 \
       portaudio19-dev \
       alsa-utils \
       libasound2-plugins \
       libcanberra-gtk-module \
       libcanberra-gtk3-module \
       ffmpeg \
       pulseaudio-utils \
       iputils-ping \
       net-tools \
    && rm -rf /var/lib/apt/lists/* \
    && rosdep init \
    && rosdep update --rosdistro humble

# ---- Layer 1c — T-42 vision deps 5건 명시 (rosdep transitive 부재 회피) ----
# package.xml 측 omni_kit/src/vision/object_detector/ 가 <exec_depend>python3-opencv /
# python3-numpy / python3-yaml / tf2_sensor_msgs / visualization_msgs</exec_depend> 선언하지만,
# image build 시점 우리 코드 (omni_kit/src/vision) 측 부재 (host bind-mount design) =
# Layer 3b 측 rosdep --from-paths src 측 resolve 안 함 → cv2 ImportError at rgbd_box_monitor.
# image-level explicit install 보강으로 회피.
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends \
       ros-humble-tf2-sensor-msgs \
       ros-humble-visualization-msgs \
       python3-opencv \
       python3-numpy \
       python3-yaml \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# ---- Layer 2 — Python pip ----
COPY omni_kit/requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir -r /tmp/requirements.txt

# ---- Layer 2b — RealSense DDS client runtime ----
# client PC/container는 Jetson rs-dds-adapter가 broadcast한 D415를
# DDS-enabled pyrealsense2로 직접 discovery한다. legacy pyrealsense2_net은 사용하지 않는다.
COPY scripts/setup/realsense/install_librealsense_python_dds.sh /tmp/install_librealsense_python_dds.sh
RUN chmod +x /tmp/install_librealsense_python_dds.sh \
    && LIBREALSENSE_VERSION="$LIBREALSENSE_VERSION" \
       BUILD_ROOT=/tmp/realsense-python-dds-build \
       /tmp/install_librealsense_python_dds.sh \
    && rm -rf /tmp/realsense-python-dds-build /tmp/install_librealsense_python_dds.sh /var/lib/apt/lists/*

# ---- Layer 3 — 외부 ROS2 vcs import + T-06 패치 ----
# post_vcs_import.sh는 SCRIPT_DIR/../.. 를 워크스페이스 루트로 가정 — image 경로를 host와 동일 구조로 유지.
WORKDIR /opt/voice_robot_ws
RUN mkdir -p omni_kit/src/external scripts/setup
COPY omni_kit/dependencies.repos omni_kit/dependencies.repos
COPY scripts/setup/post_vcs_import.sh scripts/setup/post_vcs_import.sh
RUN chmod +x scripts/setup/post_vcs_import.sh \
    && cd omni_kit \
    && vcs import src/external < dependencies.repos \
    && bash ../scripts/setup/post_vcs_import.sh

# ---- Layer 3a' — T-41 friction_model 회피 (apt pin + 동료 동일 .deb install) ----
# apt repo 측 ros-humble-ur-description 2.10.0+ (20260422 빌드)이 URDF ros2_control.xacro 측
# friction_model GPIO 13건을 declare하지만 vcs Universal_Robots_ROS2_Driver 2.12.0 측 C++
# export_command_interfaces 미구현 → init_resource_manager abort (Wrong state or command
# interface configuration, missing friction_model/viscous_0..coulomb_5/async_success).
# 해법: 동료 동일 옛 버전 (ur-description 2.9.0 / ur-client-library 2.7.0) 강제 install +
# apt preferences pin priority 1001로 신버전 upgrade 차단.
# .deb 출처: voice_robot:dev-backup-20260514 측 dpkg-repack 재구성 산출물.
COPY .docker/apt-preferences/ros-ur-pin /etc/apt/preferences.d/ros-ur-pin
COPY .docker/local-debs/ /tmp/local-debs/
RUN apt-get update \
    && apt-get install -y --no-install-recommends /tmp/local-debs/*.deb \
    && rm -rf /tmp/local-debs /var/lib/apt/lists/*

# ---- Layer 3b — 외부 패키지 의존성 자동 설치 (rosdep) ----
# UR Driver / OnRobot driver / ros2_control / moveit 등 transitive 의존성을 apt로 일괄 설치.
# --skip-keys 정합:
#   - warehouse_ros_mongo: ROS 2 Humble apt repo에서 broken (MongoDB 의존성 deprecate).
#     ur5_quickstart.md 호스트 빌드 안내문도 동일 skip 적용.
#   - message_generation: ROS 1 잔재. ROS 2 Humble에는 불필요.
RUN apt-get update \
    && cd /opt/voice_robot_ws/omni_kit \
    && rosdep install --from-paths src --ignore-src -r -y --rosdistro humble \
       --skip-keys "warehouse_ros_mongo message_generation" \
    && rm -rf /var/lib/apt/lists/*

# ---- Layer 4 — colcon build (외부 패키지만) ----
# 우리 코드(omni_kit/src/voice 등)는 image에 박지 않음 — host bind-mount(/workspace)에서 진입 후 build (live dev).
RUN cd /opt/voice_robot_ws/omni_kit \
    && bash -c "source /opt/ros/humble/setup.bash && colcon build --symlink-install"

# ---- /etc/asound.conf — ALSA → PulseAudio redirect (T-26 보강) ----
# PortAudio backend가 PulseAudio hostapi 박지 마 박힌 흐름 (ALSA + OSS만 박힘)
# = sounddevice가 ALSA hw 직접 진입 박는 함정 (default 48kHz vs tts_node 24kHz
# playback) → paInvalidSampleRate.
# libasound2-plugins (ALSA type pulse plugin) + /etc/asound.conf의 ALSA default
# → PulseAudio redirect 흐름 = sample rate 자동 변환 정합.
# fallback "sysdefault" = PulseAudio daemon 박지 마 박힌 헤드리스 환경 best-effort.
RUN cat > /etc/asound.conf <<'EOF'
pcm.!default {
    type pulse
    fallback "sysdefault"
}
ctl.!default {
    type pulse
    fallback "sysdefault"
}
EOF

# ---- ~/.bashrc — `docker compose exec bash` 진입 시 자동 source overlay ----
# entrypoint(docker_entrypoint.sh)는 컨테이너 main process에서만 동작.
# `docker compose exec voice_robot bash`는 entrypoint 우회 → ROS2 환경 source 누락.
# .bashrc에 3-layer overlay 박아 interactive bash 진입 시 자동 source.
RUN cat > /root/.bashrc <<'EOF'
[ -f /usr/share/bash-completion/bash_completion ] && source /usr/share/bash-completion/bash_completion
[ -f /usr/share/colcon_argcomplete/hook/colcon-argcomplete.bash ] && source /usr/share/colcon_argcomplete/hook/colcon-argcomplete.bash
source /opt/ros/humble/setup.bash
[ -f /opt/voice_robot_ws/omni_kit/install/setup.bash ] && source /opt/voice_robot_ws/omni_kit/install/setup.bash
[ -f /workspace/omni_kit/install/setup.bash ] && source /workspace/omni_kit/install/setup.bash
cd /workspace/omni_kit
EOF

# ---- Entrypoint ----
COPY scripts/setup/docker_entrypoint.sh /opt/voice_robot_ws/scripts/setup/docker_entrypoint.sh
RUN chmod +x /opt/voice_robot_ws/scripts/setup/docker_entrypoint.sh

# ---- Runtime defaults ----
# ROS_DOMAIN_ID — 일단 default(0)로 운영. 팀원 노드 충돌 시 1~232로 변경
# (.bashrc + compose env + 이 값 3곳 동기).
ENV ROS_DOMAIN_ID=0 \
    VOICE_ROBOT_PROFILE=ssafy \
    VOICE_ROBOT_CONFIG_DIR=/workspace/omni_kit/config/network \
    REALSENSE_BRIDGE_CONFIG=/workspace/omni_kit/config/network/realsense_bridge.yaml \
    RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
    DISPLAY= \
    QT_X11_NO_MITSHM=1 \
    XAUTHORITY=/root/.docker.xauth \
    NVIDIA_DRIVER_CAPABILITIES=all \
    LLM_AGENT_MOCK_DRIVER=false \
    GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.anthropic.com \
    GMS_MODEL=claude-sonnet-4-5-20250929 \
    HF_HOME=/root/.cache/huggingface \
    PYTHONUNBUFFERED=1

WORKDIR /workspace/omni_kit
ENTRYPOINT ["/opt/voice_robot_ws/scripts/setup/docker_entrypoint.sh"]
CMD ["bash"]
