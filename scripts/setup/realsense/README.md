# scripts/setup/realsense/

Jetson Orin Nano에서 Intel RealSense D415를 DDS device로 재방송하기 위한 셋업 자산.

## 포함 파일

- `install_librealsense_dds_adapter.sh`
  - target Jetson에서 `librealsense v2.57.7`을 `BUILD_WITH_DDS=ON`으로 빌드
  - `realsense_bridge.yaml`의 `edge_device.ip_cidr`로 DDS UDP whitelist를 렌더링해 `/root/.realsense-config.json`에 설치
  - `rs-dds-adapter`, `rs-dds-sniffer`, `rs-enumerate-devices`, `rs-fw-update`를 설치
- `install_librealsense_python_dds.sh`
  - client PC / Docker image에 DDS-enabled `pyrealsense2`와 debug tools를 설치
- `configure_edge_network.sh`
  - `omni_kit/config/network/realsense_bridge.yaml`의 `edge_device.ip_cidr`를 Jetson NIC에 적용
- `install_systemd_service.sh`
  - `realsense-dds-adapter.service`를 렌더링하고 `/etc/systemd/system/`에 설치
  - 기존 `realsense-rs-server.service`가 있으면 disable/stop 처리
- `install_prebuilt_dds_adapter_runtime.sh`
  - 이미 빌드된 `BUILD_ROOT`의 runtime을 `/usr/local`과 `/root/.realsense-config.json`에 설치하고 service restart
- `install_librealsense_rs_server.sh`, `install_librealsense_python_net.sh`
  - legacy 경로 방지용 stub. 실행하면 실패하고 DDS 스크립트를 안내한다.

## Jetson 기본 순서

```bash
./scripts/setup/realsense/install_librealsense_dds_adapter.sh
./scripts/setup/realsense/configure_edge_network.sh
./scripts/setup/realsense/install_systemd_service.sh
sudo systemctl restart realsense-dds-adapter.service
sudo systemctl status realsense-dds-adapter.service --no-pager
```

이미 사용자 권한 build-only 검증을 마친 빌드 산출물이 있으면 재빌드 대신 다음을 사용할 수 있다.

```bash
BUILD_ROOT=/home/ssafy/realsense-dds-adapter-build-test \
  ./scripts/setup/realsense/install_prebuilt_dds_adapter_runtime.sh
```

운영 경로는 항상 **Jetson 루트 실행 단일 systemd 서비스**다.
Jetson은 ROS 2를 필요로 하지 않고 `rs-dds-adapter`만 실행한다. ROS2 bridge는 client PC 컨테이너가 담당한다.
PC와 Jetson에 Wi-Fi, Tailscale, Docker bridge가 같이 떠 있으면 DDS video sample이 잘못된 locator로 흐를 수 있으므로,
Jetson runtime config는 `edge_device.ip_cidr`의 IP만 UDP whitelist로 사용한다.

## SDK/FW 기준

- 기본 SDK 태그: `librealsense v2.57.7`
- D415/D400 FW 기준: `5.17.0.10`
- preflight는 D415 단일 연결, USB 3.x, FW `5.17.0.10`을 확인한다. FW가 다르면 `rs-fw-update`로 먼저 업데이트한다.

## Client/Docker 검증

```bash
./scripts/setup/realsense/install_librealsense_python_dds.sh
ros2 run realsense_bringup verify_dds_device \
  --config-file omni_kit/config/network/realsense_bridge.yaml \
  --attempts 5
ros2 run realsense_bringup verify_dds_stream_rate \
  --config-file omni_kit/config/network/realsense_bridge.yaml \
  --duration-s 60 \
  --min-fps 25
```

정상 경로에서는 `pyrealsense2_net`, `rs-server`, TCP `8554`를 사용하지 않는다.
