# Network configurations (per user)

UR5/TM30S 등 실기 컨트롤러는 직결 LAN으로 잡는다 (PROJECT_BRIEF §2.2 / §3).
팀원마다 PC NIC명·IP·라우팅이 달라서 한 yaml에 박을 수 없으므로,
**사용자별로 한 파일씩** 두고 git에 함께 보관한다.

Jetson Orin Nano 기반 RealSense 브리지는 위 사용자별 PC 프로필과 별도로
**공유 edge-device yaml** 하나를 사용한다. 이 파일은 `phase1_mvp.launch.py`
자동 로드 대상이 아니며, Jetson-side RealSense bridge setup / service만 참조한다.

## 파일

| 파일 | 소유자 | 트랙 | 용도 |
|---|---|---|---|
| `jjy.yaml` | jjy (정지용 — project lead) | voice | 본인 PC 환경 (USB-Ethernet 어댑터). Dobot CR5V Phase 4 트랙 포함. |
| `sdw.yaml` | sdw (손동완) | ur5 | LAN-direct 환경. UR5 실기 점유 작업 시 참조. |
| `kkh.yaml` | kkh (김경한) | vision R&D | 본인 환경 진입 시점 갱신 path (현재 `pc` 필드 TBD). |
| `sample.yaml` | — (템플릿) | — | 새 팀원 합류 시 `cp sample.yaml <자기이니셜>.yaml` 후 채움 |
| `realsense_bridge.yaml` | 공유(Jetson) | vision | Jetson Orin Nano의 D415 `rs-dds-adapter` / DDS 설정 |
| `realsense_bridge.sample.yaml` | — (템플릿) | vision | Jetson bridge 설정 사본이 필요할 때 참조 |

## 신규 합류 절차

```bash
cd omni_kit/config/network
cp sample.yaml <자기이니셜>.yaml
# 본인 환경 값으로 모든 TBD 교체 (Owner / Last updated / pc.*)
git add <자기이니셜>.yaml
git commit -m "chore(config): add network/<자기이니셜>.yaml"
```

## 인터페이스명 확인 방법

```bash
ip -br link
```
일반적으로:
- `enp*` / `eno*` — 메인보드 내장 NIC
- `enx<MAC>` — USB-Ethernet 어댑터
- `wlp*` — 무선 (직결 셋업에는 안 씀)

UR5와 직결한 케이블이 꽂힌 인터페이스의 이름이 `ethernet_interface` 값.

Jetson도 같은 방식으로 `edge_device.ethernet_interface`를 확인한다.

## IP 충돌 방지

같은 LAN에 두 사람 이상 들어올 경우, **각자 PC IP 호스트 옥텟을 다르게** 잡는다.

- 로봇: `192.168.1.11` (고정, 2026-05-01 lab network reconfig 반영)
- OnRobot Compute Box: `192.168.1.1` (고정)
- 사용자별 PC: `192.168.1.100`(손동완), `192.168.1.101`(정지용), `192.168.1.102`(김경한) — 신규는 비어 있는 호스트 옥텟 골라 잡기

## 사용 시점 (현재 / 향후)

- **현재**: `phase1_mvp.launch.py` 진입 시 yaml 자동 로드 (4-tier 우선순위, §yaml-driven launch). PC 정적 IP 할당 명령(`nmcli con add ...`) 작성 시에도 손으로 참조.
- **향후**: `scripts/`에 yaml 기반 정적 IP 자동 적용 (`nmcli` 자동화) 가능.

## yaml-driven launch (`phase1_mvp.launch.py`)

`phase1_mvp.launch.py`는 진입 시 다음 4-tier 우선순위로 yaml을 선택하여
`robot_controller.ip`(→ `robot_ip`)과 `gripper.compute_box_ip`(→ `compute_box_ip`)을 자동 로드합니다.

### yaml 선택 우선순위 (4-tier)

| 순위 | 흐름 | 사용 예 |
|---|---|---|
| 1 | CLI `config_profile:=<name>` | `ros2 launch ur5_voice_app phase1_mvp.launch.py config_profile:=lab` |
| 2 | 환경 변수 `VOICE_ROBOT_PROFILE=<name>` | `VOICE_ROBOT_PROFILE=lab ros2 launch ur5_voice_app phase1_mvp.launch.py` |
| 3 | PC IP 자동 감지 (`192.168.1.0/24`) — `pc.ip_cidr` 매칭 yaml 자동 선택 | `ros2 launch ur5_voice_app phase1_mvp.launch.py` (인자 없음) |
| 4 | `sample.yaml` fallback (+ warning) | (위 모두 실패 시) |

### config 디렉토리 위치

| 순위 | 흐름 |
|---|---|
| 1 | 환경 변수 `VOICE_ROBOT_CONFIG_DIR` (override — 디버깅·테스트 임시 주입) |
| 2 | `<ws>/omni_kit/config/network/` (default) — `realpath(__file__)` 기반 source tree 참조. `colcon build --symlink-install` 가정 (프로젝트 표준 빌드 플래그). |

### CLI 단발 override

`robot_ip`, `compute_box_ip` 인자에 직접 값을 주면 yaml 로드를 무시하고 그 값을 씁니다.

```bash
# yaml 로드 흐름은 그대로, 단 robot_ip만 임시로 다른 값 사용
ros2 launch ur5_voice_app phase1_mvp.launch.py robot_ip:=192.168.1.99
```

### 진입 시 로그 예시

```
[INFO] [network] config dir: /home/<user>/.../omni_kit/config/network (source tree (symlink-install))
[INFO] [network] config: /home/<user>/.../jjy.yaml (PC IP auto-detect (PC IPs: ['192.168.1.101']))
[INFO] [network] robot_ip := 192.168.1.11 (yaml)
[INFO] [network] compute_box_ip := 192.168.1.1 (yaml)
```

### 새 팀원 합류 시

1. `cp sample.yaml <자기이니셜>.yaml`
2. `pc.ip_cidr` / `pc.ethernet_interface` / `gripper.compute_box_ip` 본인 환경에 맞춰 갱신
3. `colcon build --symlink-install`
4. 진입 시 PC IP 자동 감지로 본인 yaml이 자동 선택됨

## 보안

- 사설 대역 IP만 — git 공개 OK.
- **절대 넣지 말 것**: 비밀번호, SSH 개인키, API 토큰, 외부 망 IP.
- 누군가 실수로 넣은 게 보이면 즉시 git history rewrite + rotation.

## RealSense bridge (`realsense_bridge.yaml`)

Jetson-side D415 DDS adapter bridge는 다음 키를 사용한다.
`client.depth.colorizer.enable: true`이면 bridge가 raw depth(`16UC1`)는 그대로 유지한 채
추가로 `/camera/depth/image_colorized` `rgb8` 토픽을 퍼블리시한다.

| 키 | 의미 |
|---|---|
| `transport` | 현재는 `dds_adapter` 고정 |
| `edge_device.model` | 현재는 `jetson_orin_nano` 고정 |
| `edge_device.ethernet_interface` | Jetson NIC 이름 |
| `edge_device.ip_cidr` | Jetson 관리/static IP. DDS 스트리밍 endpoint가 아니라 SSH, USB 상태 확인, systemd/log 확인에 사용 |
| `edge_device.gateway` | 직결 LAN이면 보통 `0.0.0.0` |
| `camera.model` | 현재는 `d415` 고정 |
| `camera.serial_no` | 다중 D415 구분이 필요한 경우만 사용 |
| `camera.firmware_version` | D415 요구 FW. 기본 `5.17.0.10` |
| `dds.domain_id` | `rs-dds-adapter`와 PC bridge가 공유할 DDS domain ID |
| `dds.interface_whitelist` | 선택값. 지정하면 PC bridge가 이 로컬 IP만 DDS UDP locator로 사용. 비워두면 `edge_device.ip_cidr`로 가는 PC NIC IP를 자동 계산 |
| `server.adapter_binary` | 기본 `rs-dds-adapter` |
| `server.sniffer_binary` | 기본 `rs-dds-sniffer` |
| `server.enumerate_binary` | 기본 `rs-enumerate-devices` |
| `server.respawn_delay_s` | adapter 재시작 대기 시간 |
| `client.namespace` | ROS2 publish namespace (`/camera/...`) |
| `client.connect_timeout_s` | 최초 연결/프레임 대기 timeout (현재 tracked 기본 `15.0`) |
| `client.retry_interval_s` | DDS discovery/stream 실패 시 재시도 간격 |
| `client.qos_profile` | `sensor_data` 또는 `system_default` (`sensor_data`면 RViz pointcloud도 best-effort로 맞춘다) |
| `client.color.*` | color image width / height / fps |
| `client.depth.*` | depth image width / height / fps |
| `client.depth.colorizer.enable` | `true`면 colorized depth image를 `/camera/depth/image_colorized`로 추가 publish |
| `client.frame_ids.*` | color, depth, pointcloud message frame_id |
| `client.pointcloud.enable` | `true`면 `/camera/depth/color/points` publish |
| `client.pointcloud.max_hz` | pointcloud publish upper bound. RealSense DDS 기본값은 image FPS 우선을 위해 `5.0` |
