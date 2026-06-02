# [vision] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: Intel RealSense D415(eye-in-hand) 기반 RGB-D 인식·hand-eye 캘리브레이션·픽 포즈 추출·LLM/로봇 통합 (`omni_kit/src/vision/`, `docs/vision/`)

---

## 1. 한 줄 요약

손목에 부착된 RealSense D415로 **테이블 위 박스형 작업물의 6D 픽 포즈를 추출**해 LLM·로봇 제어 스택과 같은 인터페이스로 연결한다.
deep model 없이 **RGB-D geometry + 색상 HSV 보조 + temporal filter**만으로 MVP 적정 정확도를 확보하는 실용 노선이며, CAD 기반 6D pose(FoundationPose) 등은 별도 POC로 분리.

---

## 2. 하드웨어·환경

| 항목 | 값 |
|---|---|
| 카메라 | OnRobot Eyes ≡ **Intel RealSense D415** (lsusb 확인) |
| 마운트 | 플랜지 → Eyes → Quick Changer → 그리퍼 (**eye-in-hand**) |
| 컴퓨팅 | 로봇 PC (CUDA 12.6 / RTX 4070) 또는 별도 Jetson Orin Nano(연결 가이드 `docs/HW_ARCHITECTURE.md`) |
| 깊이 출력 | `/camera/depth/color/points` (포인트클라우드) |
| 컬러 출력 | `/camera/color/image_raw`, `/camera/color/camera_info` |
| 기준 프레임 | `base_link` (UR5 base) |

---

## 3. 패키지 구성 (`omni_kit/src/vision/`)

| 패키지 | 책임 |
|---|---|
| **`realsense_bringup`** (Python) | RealSense 디바이스 probe·DDS 어댑터(server↔client 분리)·rviz 모니터, network device 지원 |
| **`object_detector`** (Python) | RGB-D 박스 디텍터, hand-eye 캘리브레이션 도구 모음, vision pick 선택 로직 |
| **`pcl_object_detector`** (C++) | PCL 기반 RGB-D 포인트클라우드 디텍터 (Python 디텍터의 백엔드 옵션) |

### 3.1 `realsense_bringup` 핵심 노드

- `rs_server_supervisor` — D415 디바이스 가동·재시도, network 디바이스 대응.
- `rs_dds_adapter_supervisor` — Realsense → ROS2 DDS 어댑터 supervisor.
- `rs_client_bridge` — 토픽 client 측 브리지.
- `monitor_image_streams` — RGB/Depth 스트림 rate 검증.
- launch: `rs_server.launch.py`, `rs_client.launch.py`, `rs_dds_adapter.launch.py`, `monitor_realsense_rviz.launch.py`.

### 3.2 `object_detector` 핵심 모듈

| 파일 | 역할 |
|---|---|
| `rgbd_box_detector.py` | 메인 디텍터 — ROI 필터 → 테이블 평면 제거 → 클러스터링 → expected box prior → PCA yaw → pose publish |
| `box_detector.py` | 박스 형상 가정 기반 직육면체 매칭 |
| `image_assist.py` | HSV 컬러 마스크 + 윤곽선 보조 (`yaw_fusion`으로 RGB yaw를 깊이 yaw와 융합) |
| `temporal_filter.py` | 프레임간 트래킹 + 손실 timeout(1.0s) |
| `vision_pick_selection.py` | 다중 후보 중 select / lost 결정 |
| `checkerboard.py`, `hand_eye_calibration.py`, `solve_hand_eye_calibration.py` | 손목-카메라 hand-eye calibration solver (`cv2.calibrateHandEye`) |
| `capture_hand_eye_sample.py` / `..._interactive.py` | 캘리브레이션 샘플 캡처 |
| `publish_hand_eye_tf.py`, `verify_hand_eye_tf.py` | `tool0 → camera_color_optical_frame` TF static publisher + 검증 |
| `ur5_kinematics.py` | DH 기반 nominal FK (MoveIt FK가 없을 때 폴백) |
| `rgbd_box_metrics.py`, `rgbd_box_monitor.py` | OpenCV 모니터 + metrics |

---

## 4. 인식 파이프라인 (`vision_picking.yaml`)

```
RealSense D415 ─▶ /camera/depth/color/points ──┐
                  /camera/color/image_raw      │
                                               ▼
              ┌───────────── rgbd_box_detector ─────────────┐
              │ 1. ROI 박스(base_link 기준 x/y/z 범위)        │
              │ 2. table_height + clearance 평면 제거          │
              │ 3. voxel downsample 2 mm → 클러스터링          │
              │ 4. expected_box prior (60×40×20 mm)            │
              │ 5. PCA로 long-axis yaw 추정                    │
              │ 6. HSV mask(검정/색상별) 융합 (yaw_weight 0.8) │
              │ 7. temporal filter — 6 cm 추적 / 1 s timeout   │
              │ 8. pick_z = top + 10 mm, support snap 6 mm     │
              └───────────────┬────────────────┬───────────────┘
                              ▼                ▼
              /vision/pick_pose    /vision/pick_poses (다중)
              (geometry_msgs/PoseStamped)  +  /vision/pick_debug_markers
```

핵심 파라미터(기본값):

| 파라미터 | 값 |
|---|---|
| ROI x | 0.14 ~ 0.60 m |
| ROI y | -0.26 ~ 0.51 m |
| ROI z | 0.0 ~ 0.08 m |
| voxel | 2 mm |
| cluster tolerance | 35 mm |
| expected box | 60 × 40 × 20 mm |
| top offset | 10 mm |
| 추적 거리 | 60 mm / lost 1.0 s |

---

## 5. Hand-Eye Calibration

- 손목 부착 RealSense → solver가 `tool0 → camera_color_optical_frame` **직접 출력** (OpenCV `calibrateHandEye` 결과를 invert하지 않음).
- 캘리브 워크플로:
  1. `capture_hand_eye_samples_interactive.py` — `PICK_READY` 등 다양한 자세에서 체크보드 샘플 캡처.
  2. `solve_hand_eye_calibration.py` — 샘플 → TF 추정.
  3. `hand_eye_calibration.yaml` 갱신 → `publish_hand_eye_tf.py`가 static TF로 publish.
  4. `verify_hand_eye_tf.py` — 변환 검증.
- 기본 체크보드: 15 × 7 inner corners, 15.5 mm.
- 가이드: `docs/vision/SAMPLE_CAPTURE_GUIDE.md`, `TUNE_VISION_PARAMETERS.md`.

---

## 6. 로봇·LLM 통합 인터페이스

vision 결과는 그대로 `voice_robot_interfaces`로 흘러간다:

| 인터페이스 | 흐름 |
|---|---|
| **msg `VisionPickPose`** | label, rank, pose, dims, yaw, confidence, support_snapped, yaw_source 등 |
| **msg `VisionPickPoseArray`** | 다중 후보 + `selected_label` + `selection_state` |
| **srv `SelectVisionPickPose`** | `label` / `clear_selection`으로 1개 선택 → selected_pose 반환 |
| **srv `CorrectGraspWithVision`** | reference_waypoint 위 작업물 중심점 추출 → corrected_pose + dx/dy/dz_mm (base_link 기준) |
| **action `MoveToPose`** | 선택된 pick_pose를 그대로 Pilz PTP/LIN으로 실행 |

→ LLM tool 측은 `CorrectGraspWithVision` srv가 미연결인 환경에서도 **mock-first 핸들러(±5 mm synthetic)**로 fallback해 시연 지속성 보장.

---

## 7. 운영·검증 도구

- `scripts/vision/launch_realsense_rviz.sh`, `monitor_realsense_rviz.sh` — RViz 검증.
- `scripts/vision/vision_waypoint_test_tmux.sh` — 6분할 tmux로 detector·TF·픽 흐름 동시 모니터.
- `docs/vision/VISION_MOVE_TO_WAYPOINT_GUIDE.md`, `VISION_WAYPOINT_TMUX_GUIDE.md` — 단계별 검증 시나리오.

---

## 8. 기술 선정 검토 — 도입 vs 보류 (`docs/vision/PPF_FOUNDATIONPOSE_DOPE_ADOPTION_REVIEW.md`)

| 후보 | 판단 | 이유 (요약) |
|---|---|---|
| **현재 RGB-D geometry detector 유지** | 채택 | 단순 박스 형상에 충분, MVP 시연 안정성 우선 |
| OpenCV PPF | 보류 (CAD 기반 POC로만) | CAD/normal 필요, 튜닝 비용 큼 |
| Isaac ROS FoundationPose | 중기 POC 1순위 | novel object 6D pose 강점, 단 Jazzy/TensorRT 환경 분리 필요 |
| Isaac ROS DOPE | 비추천 | object별 학습 모델·합성 데이터셋 필요, 저텍스처 박스 부적합 |

→ **현재 노선**: 색상 확장은 새 6D pose 모델 대신 HSV mask + image assist 후보 scoring 확장이 더 빠르다.

---

## 9. 시연·발표에서 보여줄 포인트

1. **eye-in-hand RealSense D415** + **hand-eye 캘리브레이션** — 손목이 움직여도 base_link 기준 정확한 pick pose 산출.
2. **deep model 없이 RGB-D geometry + HSV + PCA + temporal filter**로 시연 신뢰성 확보.
3. **mock-first LLM 통합** — vision srv 미연결 환경에서도 LLM 흐름은 ±5 mm synthetic으로 끝까지 진행 → 데모 안전망.
4. **`VisionPickPoseArray` 다중 후보** + `SelectVisionPickPose` srv로 LLM이 명시적으로 라벨을 선택 가능.
5. 기술 선택 의사결정 자체를 문서화 — FoundationPose/DOPE/PPF 도입 검토 보고서 보유.

---

## 10. 향후 개선 후보

- Isaac ROS FoundationPose POC를 별도 Jazzy 컨테이너에서 실행해 CAD 기반 novel object 흡수.
- 색상 확장: HSV mask multi-label + label별 scoring weight.
- temporal filter를 Kalman 기반으로 업그레이드해 occlusion 견고성 향상.
- 캘리브레이션 자동화 워크플로(자세 시퀀스 자동 실행 + 샘플 자동 분류).
