# PPF / FoundationPose / DOPE 도입 검토 보고서

작성일: 2026-05-15

## 범위

이 문서는 현재 `omni_kit` 비전 기반 pick-and-place 파이프라인에 다음 세 후보를 도입할지 검토한 결과다.

- OpenCV PPF surface matching
- NVIDIA Isaac ROS `isaac_ros_foundationpose`
- NVIDIA Isaac ROS `isaac_ros_dope`

기존 전체 조사 문서인 `docs/vision/3D_OBJECT_POSE_LIBRARIES_REPORT.md`는 후보군 전반을 다룬다. 이 문서는 위 세 후보를 실제 프로젝트 구조, 현재 Docker/ROS2 환경, 기존 detector 입출력과 맞춰 더 좁게 판단한다.

## 현재 프로젝트 기준선

현재 `object_detector`는 RealSense RGB-D 입력을 사용한다.

| 항목 | 현재 상태 |
|---|---|
| 3D 입력 | `/camera/depth/color/points` |
| 2D 입력 | `/camera/color/image_raw`, `/camera/color/camera_info` |
| 기준 프레임 | `base_link` |
| 출력 | `/vision/pick_pose` (`geometry_msgs/PoseStamped`) |
| 보조 출력 | `/vision/pick_debug_markers`, metrics |
| 주요 처리 | ROI filtering, table filtering, clustering, expected box prior, PCA yaw, HSV image assist, temporal filter |
| 현재 대상 | 단순 박스형 블럭. 현재 설정은 검은색 HSV mask가 기본이고 색상 후보는 추가 가능 |
| 실행 환경 | ROS2 Humble 기반 `voice_robot:dev` / `voice_robot-dev` 컨테이너 |

따라서 새 pose 라이브러리는 다음 중 하나여야 한다.

1. 현재 detector를 대체해 바로 `/vision/pick_pose`를 안정적으로 낼 수 있어야 한다.
2. 현재 detector의 cluster, mask, depth 기반 pose를 보조하거나 검증하는 모듈이어야 한다.
3. 장기적으로 CAD mesh 기반 다물체/복잡 형상으로 확장할 때 독립 POC로 가치가 있어야 한다.

## 결론 요약

| 후보 | 도입 판단 | 현재 MVP 적합도 | 핵심 이유 |
|---|---|---:|---|
| OpenCV PPF surface matching | 단기 운영 도입 보류, geometry POC 후보 | 중간 | CAD/model point cloud와 normal이 필요하고 튜닝 비용이 있다. 단순 직육면체 블럭에는 현재 depth geometry가 더 단순하다. |
| `isaac_ros_foundationpose` | 중기 POC 1순위, 즉시 교체는 비추천 | 중간-높음 | CAD mesh + RGB-D + mask가 있으면 novel object 6D pose 후보로 강하다. 다만 최신 Isaac ROS 문서는 ROS2 Jazzy/GPU/TensorRT 환경을 전제로 하므로 현재 Humble 컨테이너와 환경 분리가 필요하다. |
| `isaac_ros_dope` | 현재 블럭 pick에는 비추천 | 낮음 | known object별 학습 모델이 필요하고 RGB 중심이다. 검은색/저텍스처/색상 변형 블럭에는 데이터 구축 비용 대비 이득이 작다. |

최종 추천은 다음과 같다.

- 현재 MVP 정확도 개선은 기존 RGB-D geometry detector를 유지한다.
- 색상 확장은 새 6D pose 모델보다 HSV mask와 image assist 후보 scoring을 확장하는 편이 빠르다.
- CAD mesh가 있는 복잡 형상 물체로 넘어가면 `isaac_ros_foundationpose`를 별도 Isaac ROS 4.4/Jazzy 실험 환경에서 POC한다.
- OpenCV PPF는 deep model 없이 CAD/point cloud 정합을 검증하는 경량 POC로만 둔다.
- DOPE는 특정 제품 SKU가 고정되고 synthetic dataset/training까지 운영할 계획이 있을 때만 다시 검토한다.

## 후보 1: OpenCV PPF Surface Matching

### 기술 개요

OpenCV PPF는 `cv::ppf_match_3d::PPF3DDetector`로 제공된다. 공식 문서 기준 사용 흐름은 model point cloud를 `trainModel()`로 학습하고, scene point cloud를 `match()`에 넣어 `Pose3D` 후보를 받는 구조다. 입력 model은 normal을 포함한 `Nx6` point cloud여야 한다.

OpenCV 문서의 Python binding도 `cv.ppf_match_3d.PPF3DDetector(...)` 형태를 제공하지만, 모듈 자체는 `opencv_contrib`의 `surface_matching` 아래에 있다. 현재 프로젝트 dependency에는 `python3-opencv`가 있으나 contrib surface matching 사용 가능 여부는 컨테이너 안에서 별도 확인이 필요하다.

### 현재 프로젝트와의 통합 경로

PPF를 도입한다면 현재 detector를 대체하기보다 아래처럼 cluster 이후의 후보 pose refinement로 붙이는 편이 안전하다.

```text
/camera/depth/color/points
  -> TF transform to base_link
  -> ROI / table filtering
  -> clustering
  -> cluster cloud normal estimation
  -> OpenCV PPF match against model cloud
  -> pose 후보 score / reject
  -> /vision/pick_pose 또는 debug candidate
```

필요한 추가 작업은 다음이다.

| 작업 | 내용 |
|---|---|
| 모델 준비 | 대상 블럭 또는 CAD mesh에서 sampled point cloud 생성, normal 포함 `Nx6` 구성 |
| scene 준비 | 현재 cluster point cloud에서 normal 추정, 단위와 frame 정합 |
| dependency 확인 | `voice_robot:dev`에서 `cv2.ppf_match_3d` 또는 C++ `opencv_surface_matching` 사용 가능 여부 확인 |
| pose adapter | OpenCV `Pose3D`를 `base_link` 기준 `PoseStamped`로 변환 |
| reject logic | vote/pose score, expected size, table clearance, yaw 안정성 기준으로 실패 처리 |
| metrics | PPF runtime, 후보 수, best score, 기존 PCA yaw와 차이를 기록 |

### 장점

- 딥러닝 학습 없이 3D model 기반 pose 후보를 만들 수 있다.
- 현재 프로젝트가 이미 RGB-D point cloud와 cluster를 가지고 있어 입력 전처리의 일부를 재사용할 수 있다.
- CUDA/TensorRT/Isaac ROS dependency 없이 CPU 기반 POC가 가능하다.

### 한계와 리스크

- 단순 직육면체는 표면 대칭성이 높아 yaw 또는 180도 회전 구분이 불안정할 수 있다.
- RealSense depth point cloud의 sparse/noisy edge에서 normal 품질이 성능을 좌우한다.
- 검은색/색상 구분에는 도움이 되지 않는다. PPF는 geometry matching이므로 색상 후보 분리는 별도 image assist가 계속 필요하다.
- ROS2 wrapper와 `PointCloud2` 변환, normal estimation, score 정책을 직접 구현해야 한다.
- contrib 모듈이 현재 OpenCV 패키지에 없으면 OpenCV 재빌드 또는 `opencv-contrib-python` 계열 설치 검토가 필요하다.

### 판단

현재 블럭 pick에는 기존 clustering + PCA + expected box prior가 더 직접적이다. PPF는 다음 조건이 생길 때 POC한다.

- 대상이 단순 박스가 아니라 CAD/model 기반 pose가 필요한 형상으로 바뀐다.
- 기존 PCA yaw만으로는 집기 방향이 부족하다.
- deep learning 기반 모델보다 가벼운 CPU geometry matching을 먼저 검증하고 싶다.

예상 비용은 POC 2-4일, 운영 수준 hardening 1-2주다.

## 후보 2: Isaac ROS FoundationPose

### 기술 개요

`isaac_ros_foundationpose`는 NVIDIA Isaac ROS Pose Estimation 패키지 중 novel object 6D pose estimation/tracking 후보이다. NVIDIA 공식 저장소는 FoundationPose를 재학습 없이 novel object에 적용할 수 있는 패키지로 설명하며, refine model과 score model을 TensorRT engine으로 변환해 사용한다.

최신 Isaac ROS 문서 기준 quickstart는 `ros-jazzy-isaac-ros-foundationpose` binary package 또는 `release-4.4` source build를 사용한다. 지원 플랫폼도 ROS2 Jazzy, Jetson Thor/Ubuntu 24.04 x86_64 + NVIDIA GPU/CUDA 13 계열을 기준으로 설명된다. 현재 프로젝트의 기본 컨테이너는 ROS2 Humble 기반이므로 같은 컨테이너에 바로 섞는 방식은 리스크가 크다.

### 공식 API 관점의 입출력

FoundationPose node는 다음 입력을 구독한다.

| Topic | Interface | 의미 |
|---|---|---|
| `pose_estimation/depth_image` | `sensor_msgs/Image` | depth image |
| `pose_estimation/segmentation` | `sensor_msgs/Image` | segmentation mask |
| `pose_estimation/image` | `sensor_msgs/Image` | rectified color image |
| `pose_estimation/camera_info` | `sensor_msgs/CameraInfo` | camera intrinsic |

주요 출력은 다음이다.

| Topic | Interface | 의미 |
|---|---|---|
| `pose_estimation/output` | `vision_msgs/Detection3DArray` | pose estimate |
| `pose_estimation/pose_matrix_output` | `isaac_ros_tensor_list_interfaces/TensorList` | tracking 입력으로 쓰는 pose matrix |

Tracking node는 `tracking/depth_image`, `tracking/image`, `tracking/camera_info`, 이전 pose matrix를 받아 `tracking/output`과 `tracking/pose_matrix_output`을 낸다.

### 현재 프로젝트와의 통합 경로

FoundationPose는 현재 detector를 즉시 대체하기보다 별도 Isaac ROS graph에서 실험하고, 결과를 adapter로 현재 topic에 연결하는 구조가 맞다.

```text
RealSense RGB image / aligned depth / CameraInfo
  -> mask or bbox 생성
      - 단기: 현재 image_assist HSV mask 재사용
      - 대안: RT-DETR/YOLO 등 detector로 bbox 생성 후 bbox-to-mask
  -> isaac_ros_foundationpose
  -> vision_msgs/Detection3DArray
  -> Detection3DArray to PoseStamped adapter
  -> /vision/pick_pose
```

필요한 추가 작업은 다음이다.

| 작업 | 내용 |
|---|---|
| 환경 분리 | 현재 Humble 컨테이너와 별도로 Isaac ROS 4.4/Jazzy dev 환경 구성 |
| GPU 확인 | NVIDIA GPU, driver, CUDA/TensorRT, Isaac ROS CLI 동작 확인 |
| 모델 준비 | refine/score ONNX 다운로드 후 TensorRT engine 변환 |
| mesh 준비 | 대상 물체 `.obj` mesh와 texture, mesh origin 정렬 |
| mask 준비 | 현재 HSV image assist를 mask topic으로 publish하거나 bbox-to-mask 경로 구성 |
| topic bridge | 현재 RealSense topic을 FoundationPose 입력 topic으로 remap |
| adapter | `vision_msgs/Detection3DArray`를 기존 `/vision/pick_pose` `PoseStamped`로 변환 |
| 검증 | pose frame, mesh origin, symmetry, table clearance, robot 접근 방향 검증 |

### 장점

- CAD mesh가 있는 novel object를 재학습 없이 적용할 수 있는 방향이다.
- RGB-D와 segmentation mask를 쓰므로 현재 프로젝트의 RealSense 입력과 개념적으로 잘 맞는다.
- estimation과 tracking 구조가 있어, 초기 pose를 잡은 뒤 low-latency tracking으로 이어갈 수 있다.
- `Detection3DArray` 출력은 장기적으로 다물체 pose 확장에 유리하다.

### 한계와 리스크

- 최신 문서 기준 ROS2 Jazzy/Isaac ROS 4.4 환경이므로 현재 ROS2 Humble 기반 `voice_robot:dev`와 직접 통합이 어렵다.
- TensorRT engine 변환, Isaac ROS CLI, NITROS 계열 dependency, GPU driver 조건이 추가된다.
- mask 품질에 민감하다. 현재 블럭처럼 검은색 저텍스처 물체는 segmentation 자체는 쉬울 수 있지만, mesh origin과 symmetry 설정이 잘못되면 pose가 pick pose와 어긋난다.
- 출력은 `Detection3DArray`이므로 현재 `PoseStamped` 소비자인 waypoint/pick controller와 adapter가 필요하다.
- FoundationPose pose estimation은 compute-intensive로 문서화되어 있고, 실시간 pick loop에서는 estimation 주기와 tracking 주기를 분리해야 한다.

### 판단

FoundationPose는 세 후보 중 장기 확장성이 가장 좋다. 다만 현재 MVP의 단순 블럭 pick 정확도 개선에는 환경 비용이 크다. 다음 조건이 충족될 때 중기 POC로 진행한다.

- NVIDIA GPU/Jetson 환경을 안정적으로 확보한다.
- 대상 물체의 CAD mesh와 texture를 준비할 수 있다.
- 현재 HSV 또는 별도 detector로 segmentation mask를 안정적으로 제공할 수 있다.
- ROS2 Jazzy Isaac ROS 환경과 현재 Humble robot stack 사이의 topic bridge 또는 별도 실험 launch 전략을 수립한다.

예상 비용은 GPU/mesh가 이미 있으면 환경+demo 3-5일, 실제 adapter와 pick 검증까지 2-4주다. segmentation/mask 생성까지 새로 만들면 더 길어진다.

## 후보 3: Isaac ROS DOPE

### 기술 개요

`isaac_ros_dope`는 known object의 6D pose를 추정하는 Isaac ROS 패키지다. NVIDIA 공식 저장소 설명 기준 DOPE는 사전 학습된 DOPE model이 필요하고, 다른 물체에 적용하려면 해당 물체 dataset으로 모델을 학습해야 한다.

공식 quickstart는 `Ketchup.pth` 모델을 ONNX로 변환하고 TensorRT engine을 사용하는 흐름이다. 문서에는 PyTorch `.pth`를 ONNX로 변환하는 단계가 있으며, Jetson에서 실행할 경우 x86_64에서 먼저 변환한 뒤 결과를 복사해야 하는 주의사항도 있다. 최신 binary package는 `ros-jazzy-isaac-ros-dope` 기준이다.

### 공식 API 관점의 입출력

DOPE Decoder node는 DNN inference 결과인 belief map tensor와 camera info를 받아 detection을 낸다.

| Topic | Interface | 의미 |
|---|---|---|
| `belief_map_array` | `isaac_ros_tensor_list_interfaces/TensorList` | DOPE network belief map output |
| `camera_info` | `sensor_msgs/CameraInfo` | camera intrinsic |
| `dope/detections` | `vision_msgs/Detection3DArray` | DOPE detection output |

주요 파라미터는 `configuration_file`, `object_name`, `enable_tf_publishing`, `map_peak_threshold`, axis rotation 보정값이다. `object_name`은 `dope_config.yaml`에 등록된 object와 그 cuboid dimension에 맞아야 한다.

### 현재 프로젝트와의 통합 경로

DOPE를 붙인다면 다음 구조가 된다.

```text
/camera/color/image_raw + /camera/color/camera_info
  -> Isaac ROS image preprocessing / DOPE inference
  -> belief map
  -> DopeDecoderNode
  -> dope/detections (Detection3DArray)
  -> Detection3DArray to PoseStamped adapter
  -> /vision/pick_pose
```

필요한 추가 작업은 다음이다.

| 작업 | 내용 |
|---|---|
| 모델 확보 | 현재 블럭 전용 DOPE model 학습 또는 호환 pre-trained model 확보 |
| synthetic data | 물체 mesh/texture, 조명, 배경, camera pose randomization 기반 dataset 생성 |
| config | `dope_config.yaml` object name, cuboid dimension, decoder threshold 설정 |
| engine 변환 | `.pth` -> ONNX -> TensorRT engine 경로 구축 |
| adapter | `Detection3DArray`를 `/vision/pick_pose`로 변환 |
| 검증 | RGB-only pose와 depth 기반 현재 pose의 차이, table clearance, yaw flip 검증 |

### 장점

- inference 자체는 FoundationPose보다 빠른 후보로 문서화되어 있다.
- known object가 고정되어 있고 학습 데이터가 충분하면 반복 생산물 pose 추정에 쓸 수 있다.
- Isaac ROS graph 안에서는 `Detection3DArray` 출력으로 다른 perception node와 연결하기 쉽다.

### 한계와 리스크

- 현재 블럭은 검은색 저텍스처 단순 직육면체라 RGB-only learned keypoint 방식의 이점이 작다.
- 색상 변형이 늘어나면 각 색/재질/조명 조건을 학습 데이터에 반영해야 한다.
- 새 물체마다 학습 또는 모델 준비가 필요하다.
- depth를 직접 grounding하지 않으므로, 현재 geometry detector보다 table clearance와 실제 pick point 검증이 약해질 수 있다.
- 최신 Isaac ROS 환경은 FoundationPose와 마찬가지로 Jazzy/GPU/TensorRT 전제가 강하다.

### 판단

현재 프로젝트에는 비추천한다. DOPE가 맞는 경우는 아래처럼 조건이 훨씬 좁다.

- pick 대상이 특정 제품 SKU로 고정된다.
- 제품의 mesh/texture와 synthetic training pipeline을 운영할 수 있다.
- RGB 기반 pose가 depth 기반 geometry보다 더 나은 이유가 명확하다.
- 모델 학습, 변환, 배포, 회귀 평가를 반복할 시간이 있다.

예상 비용은 pre-trained demo 실행 1-2일, 현재 블럭 전용 학습/검증까지 2-6주 이상이다.

## 세 후보 비교

| 기준 | OpenCV PPF | FoundationPose | DOPE |
|---|---|---|---|
| 입력 | 3D point cloud + normal | RGB + depth + mask + camera info + mesh | RGB inference output + camera info |
| 사전 정보 | model point cloud/CAD | CAD mesh/texture | object-specific trained model + cuboid |
| 재학습 | 없음 | 보통 없음 | 새 물체마다 필요 |
| 현재 입력 재사용 | point cloud cluster 재사용 가능 | RGB/depth/camera info 재사용 가능, mask 추가 필요 | RGB/camera info 재사용 가능 |
| 현재 출력과 차이 | 직접 adapter 구현 | `Detection3DArray` -> `PoseStamped` adapter 필요 | `Detection3DArray` -> `PoseStamped` adapter 필요 |
| 환경 부담 | 낮음-중간. contrib OpenCV 확인 필요 | 높음. Isaac ROS 4.4/Jazzy/GPU/TensorRT | 높음. Isaac ROS 4.4/Jazzy/GPU/TensorRT + 모델 학습 |
| 단순 블럭 적합도 | 보통 | 보통 | 낮음 |
| 복잡 CAD 물체 적합도 | 보통 | 높음 | 모델 학습 시 보통 |
| 추천 단계 | 보류 / geometry POC | 중기 POC 1순위 | 비추천 |

## 현재 코드 기준 권장 아키텍처

### 단기: 기존 detector 유지

현 단계에서는 새 라이브러리를 production path에 넣지 않는다.

```text
현재 경로 유지:
/camera/depth/color/points
/camera/color/image_raw
/camera/color/camera_info
  -> object_detector
  -> /vision/pick_pose
```

대신 다음을 우선한다.

- 색상 후보가 늘어나면 `image_assist.hsv_masks`를 확장한다.
- `rgbd_box_metrics`로 point count, reject reason, center/yaw spread를 계속 기록한다.
- yaw 안정성은 temporal filter와 image yaw fusion을 먼저 튜닝한다.
- 실패 케이스 point cloud/image snapshot을 저장해 이후 PPF/FoundationPose POC 입력으로 재사용한다.

### 중기 POC A: PPF를 debug candidate로 추가

```text
object_detector cluster
  -> PPF pose 후보
  -> 기존 PCA pose와 비교
  -> debug marker / metrics only
```

처음부터 `/vision/pick_pose`를 대체하지 않고, 기존 pose와 차이를 기록하는 shadow mode로 시작한다.

### 중기 POC B: FoundationPose 별도 graph

```text
Isaac ROS Jazzy environment
  -> FoundationPose graph
  -> Detection3DArray
  -> adapter
  -> /vision/pick_pose_shadow
```

처음에는 `/vision/pick_pose_shadow` 같은 별도 topic으로 publish하고, 실제 로봇 motion에는 연결하지 않는다. frame, mesh origin, symmetry, table clearance, runtime이 검증된 뒤에만 기존 pick path와 비교한다.

### DOPE는 보류

DOPE는 학습 데이터와 object-specific model이 핵심이므로, 현재 MVP에서 바로 POC할 우선순위가 낮다.

## 검증 계획

세 후보 중 어떤 것을 POC하더라도 공통 검증 항목은 다음이다.

| 항목 | 합격 기준 |
|---|---|
| frame 정합 | 출력 pose가 `base_link` 기준으로 현재 `/vision/pick_pose`와 비교 가능 |
| position 안정성 | 정지 물체에서 center spread가 현재 detector보다 나쁘지 않음 |
| yaw 안정성 | symmetric yaw flip이 pick 실패를 만들지 않음 |
| depth/table 안전성 | table 아래 또는 물체 바깥 pick point를 publish하지 않음 |
| reject 정책 | confidence 부족, mask 부족, depth 부족, runtime timeout 시 publish를 막음 |
| runtime | pick loop에서 허용 가능한 주기 또는 low-rate estimation + tracking 구조 확인 |
| robot dry-run | 실제 motion 전에 waypoint dry-run과 RViz marker로 접근 방향 검증 |

## 최종 도입 결정

1. 지금은 세 후보 모두 production 도입하지 않는다.
2. 단순 블럭 pick 정확도 개선은 현재 RGB-D geometry detector를 계속 개선한다.
3. OpenCV PPF는 CAD/model cloud 기반 geometry POC가 필요해질 때만 shadow mode로 붙인다.
4. Isaac ROS FoundationPose는 복잡 형상/novel object/CAD mesh 기반 pick으로 확장될 때 가장 먼저 POC한다.
5. Isaac ROS DOPE는 현재 블럭에는 부적합하며, known SKU와 학습 데이터 운영이 확정될 때만 재검토한다.

## 참고 출처

- OpenCV `PPF3DDetector` class reference: https://docs.opencv.org/4.x/db/d25/classcv_1_1ppf__match__3d_1_1PPF3DDetector.html
- OpenCV `opencv_contrib` repository: https://github.com/opencv/opencv_contrib
- OpenCV `surface_matching` module: https://github.com/opencv/opencv_contrib/tree/4.x/modules/surface_matching
- NVIDIA Isaac ROS Pose Estimation repository: https://github.com/NVIDIA-ISAAC-ROS/isaac_ros_pose_estimation
- NVIDIA Isaac ROS Pose Estimation docs: https://nvidia-isaac-ros.github.io/repositories_and_packages/isaac_ros_pose_estimation/index.html
- NVIDIA Isaac ROS FoundationPose docs: https://nvidia-isaac-ros.github.io/repositories_and_packages/isaac_ros_pose_estimation/isaac_ros_foundationpose/index.html
- NVIDIA Isaac ROS DOPE docs: https://nvidia-isaac-ros.github.io/repositories_and_packages/isaac_ros_pose_estimation/isaac_ros_dope/index.html
