
# 3D Object Pose Estimation Library Survey

작성일: 2026-05-15

## 범위

이 문서는 로봇 pick-and-place에 사용할 수 있는 rigid object 3D pose, 즉 3D translation과 3D rotation을 함께 추정하는 라이브러리와 공식 구현을 조사한 보고서다. 일반적으로 문헌에서는 이를 6D pose 또는 6DoF pose estimation이라고 부른다.

다음 항목은 범위에서 제외했다.

- 사람, 손, 얼굴, 동물 pose estimation
- 자율주행용 3D bounding box detection 전용 모델
- SLAM/VIO처럼 카메라 또는 로봇 pose만 추정하는 시스템
- 논문만 있고 재현 가능한 코드, SDK, 문서가 확인되지 않은 방법

## 결론 요약

현재 `object_detector`는 RealSense RGB-D point cloud를 `base_link`로 변환한 뒤 ROI, table filtering, clustering, PCA yaw, expected box prior, temporal filter를 적용해 `/vision/pick_pose`를 publish한다. 대상이 60x40x20mm 박스처럼 단순하고 치수가 알려진 물체라면, 이 접근은 deep 6D pose 모델보다 단순하고 디버깅 가능하며 ROS2 통합 비용이 낮다.

추가 라이브러리 도입 우선순위는 다음이 현실적이다.

| 우선순위 | 후보 | 적용 조건 | 판단 |
|---|---|---|---|
| 1 | 현재 RGB-D geometry pipeline 유지 | 알려진 직육면체, tabletop, top-down pick | 가장 적합 |
| 2 | Open3D 또는 PCL | CAD/point cloud 모델과 관측 cloud를 정합해야 할 때 | 소규모 POC 가치 있음 |
| 3 | Isaac ROS FoundationPose | NVIDIA GPU/Jetson, CAD mesh, RGB-D, bbox/mask 확보 | novel object 확장 시 1순위 |
| 4 | BOP Toolkit | 자체 알고리즘을 정량 비교하거나 dataset 평가가 필요할 때 | 평가 도구로 사용 |
| 5 | HALCON, Mech-Mind, Pickit | 상용 SDK/장비 도입 가능, 산업 bin picking 필요 | 예산/라이선스 검토 필요 |

딥러닝 기반 연구 구현은 성능은 높지만 학습 데이터, CAD mesh, GPU, dependency, ROS2 wrapper 부담이 크다. 현재 MVP 정확도 개선 작업에는 FoundationPose 계열을 제외하면 대부분 바로 도입하기보다 참고용으로 보는 편이 맞다.

## 선택 기준

| 기준 | 확인할 질문 |
|---|---|
| 센서 | RGB만 있는가, RGB-D/depth/point cloud가 있는가 |
| 사전 정보 | marker, CAD mesh, 치수, reference view, object category 중 무엇이 있는가 |
| 학습 필요성 | 새 물체마다 재학습이 필요한가 |
| ROS2 통합 | ROS2 package가 있는가, 직접 wrapper를 만들어야 하는가 |
| 실시간성 | pick loop에서 즉시 써야 하는가, low-rate pose + tracking으로 충분한가 |
| 유지보수 | 최신 Python/CUDA/ROS에서 돌아가는가 |
| 안전성 | 실패 confidence, pose covariance, reject reason을 확인할 수 있는가 |

## 빠른 의사결정 트리

| 상황                                    | 1차 후보                                       | 보조 후보                             |
| ------------------------------------- | ------------------------------------------- | --------------------------------- |
| 물체에 tag 부착 가능                         | AprilTag, OpenCV ArUco                      | ROS2 `apriltag_ros`               |
| 2D image에서 2D-3D keypoint 대응을 만들 수 있음 | OpenCV `solvePnP`, `solvePnPRansac`         | PVNet, ZebraPose류                 |
| RGB-D point cloud와 단순 형상/치수만 있음       | 현재 detector, Open3D OBB/ICP, PCL clustering | OpenCV PPF                        |
| CAD mesh와 RGB-D가 있음                   | Isaac ROS FoundationPose                    | MegaPose, SAM-6D, OpenCV PPF, PCL |
| CAD가 없고 reference scan만 가능            | OnePose, Gen6D, FS6D                        | FoundationPose model-free mode    |
| 산업 bin picking 완성품 필요                 | HALCON, Mech-Mind, Pickit                   | Zivid SDK + 별도 pose stack         |


## 라이브러리 조사

### 1. Fiducial / PnP 계열

| 라이브러리                                | 입력                     | 사전 정보                                                | 장점                                                           | 한계                                                         | 프로젝트 적합도                    |
| ------------------------------------ | ---------------------- | ---------------------------------------------------- | ------------------------------------------------------------ | ---------------------------------------------------------- | --------------------------- |
| OpenCV `solvePnP` / `solvePnPRansac` | RGB image keypoints    | 3D object point와 2D image point 대응, camera intrinsic | 가볍고 검증된 기본기. marker, checkerboard, known corner에 적합          | 대응점 검출을 별도로 해결해야 함. textureless box에는 corner 검출이 불안정할 수 있음 | calibration, fiducial 검증용   |
| OpenCV ArUco / ChArUco               | RGB image              | printed marker size, camera calibration              | 빠르고 구현 쉬움. pose 축 시각화와 calibration에 좋음                       | 물체에 marker 부착 필요. marker가 가려지면 실패                          | 현장 smoke test, fixture pose |
| AprilTag / `apriltag_ros`            | RGB image + CameraInfo | printed tag family/size                              | 로봇 연구에서 널리 쓰임. ROS2 wrapper가 `/tf`, detection topic을 publish | tag 부착 필요. 작은 tag/반사/가림에 민감                                | hand-eye 검증, 임시 기준물         |
| OpenCV PPF surface matching          | 3D scene cloud         | 3D model/point cloud                                 | 학습 없이 3D model을 scene에 matching하고 pose 후보 출력                 | normal 품질, sampling, clutter에 민감. 튜닝 비용 있음                 | CAD 기반 geometry POC         |

주요 출처:

- OpenCV PnP: https://docs.opencv.org/3.4/d5/d1f/calib3d_solvePnP.html
- OpenCV ArUco: https://docs.opencv.org/3.4/d9/d6a/group__aruco.html
- AprilTag: https://github.com/AprilRobotics/apriltag
- ROS2 AprilTag wrapper: https://github.com/christianrauch/apriltag_ros
- OpenCV PPF: https://docs.opencv.org/4.x/db/d25/classcv_1_1ppf__match__3d_1_1PPF3DDetector.html

### 2. Point Cloud / Geometry Registration 계열

| 라이브러리                                   | 기능                                                                            | 장점                                                            | 한계                                         | 프로젝트 적합도                       |
| --------------------------------------- | ----------------------------------------------------------------------------- | ------------------------------------------------------------- | ------------------------------------------ | ------------------------------ |
| Open3D                                  | FPFH + RANSAC global registration, Fast Global Registration, ICP, colored ICP | Python POC가 빠르고 시각화/point cloud 처리 편함                         | ROS2 node는 직접 작성 필요. 초기 segmentation 품질 중요 | CAD/observed cloud 정합 실험에 좋음   |
| PCL                                     | filtering, keypoint, descriptor, correspondence grouping, ICP, recognition    | C++/ROS 생태계와 잘 맞음. 3D object recognition 예제가 pose matrix까지 제공 | API가 크고 튜닝 비용이 큼                           | ROS2 C++ 통합 후보                 |
| TEASER++                                | robust 3D registration                                                        | outlier가 많은 correspondence에서도 강함. C++/Python/MATLAB binding   | correspondence frontend는 별도로 필요            | noisy correspondence가 문제일 때 후보 |
| libpointmatcher                         | ICP 중심 point cloud alignment                                                  | robotics용 C++ ICP library, Python binding                     | global initialization은 별도 필요               | scan matching/정합 보조            |
| VTK `vtkIterativeClosestPointTransform` | surface ICP transform                                                         | VTK pipeline 안에서 편리                                           | robotics ROS2 perception 주력 후보는 아님         | 시각화/mesh toolchain 보조          |

현재 박스 검출은 full CAD matching보다 segmentation + PCA가 더 간단하다. Open3D/PCL/TEASER++는 대상 물체가 복잡해지거나 CAD model 기반 pose가 필요해질 때 도입하는 편이 낫다.

주요 출처:

- Open3D ICP/global registration: https://www.open3d.org/docs/release/tutorial/pipelines/icp_registration.html, https://www.open3d.org/docs/release/tutorial/pipelines/global_registration.html
- PCL registration: https://pcl.readthedocs.io/projects/tutorials/en/pcl-1.12.0/registration_api.html
- PCL correspondence grouping: https://pcl.readthedocs.io/projects/tutorials/en/latest/correspondence_grouping.html
- TEASER++: https://github.com/MIT-SPARK/TEASER-plusplus
- libpointmatcher: https://github.com/norlab-ulaval/libpointmatcher
- VTK ICP: https://vtk.org/doc/nightly/html/classvtkIterativeClosestPointTransform.html

### 3. ROS2 / NVIDIA 계열

| 패키지 | 입력 | 새 물체 대응 | 특징 | 판단 |
|---|---|---|---|---|
| `isaac_ros_foundationpose` | RGB, depth, bbox/mask, CAD mesh | 재학습 없이 novel object 지원 | FoundationPose를 ROS2/TensorRT/C++ graph로 제공. pose estimation은 무겁고 tracking은 더 빠름 | CAD mesh 확장 시 최우선 POC |
| `isaac_ros_dope` | RGB | 새 물체는 학습 필요 | known object 6DoF pose, 빠른 inference, time-tested | known SKU가 고정되고 synthetic training 가능할 때 |
| `isaac_ros_centerpose` | RGB | category-level 모델 필요 | 2D detection, 2D keypoint, 6DoF up-to-scale, 3D cuboid dimension 회귀 | category-level object에 적합, box pick MVP에는 과함 |

NVIDIA 공식 `isaac_ros_pose_estimation` 저장소는 FoundationPose, DOPE, CenterPose ROS2 package를 함께 제공한다. 2026-05-15 기준 GitHub에는 4.4.0 release가 2026-05-01 최신 release로 표시되어 있고, 문서에는 2026-04-30 업데이트가 반영되어 있다.

주요 출처:

- Isaac ROS Pose Estimation: https://github.com/NVIDIA-ISAAC-ROS/isaac_ros_pose_estimation
- Isaac ROS FoundationPose docs: https://nvidia-isaac-ros.github.io/v/release-3.1/concepts/pose_estimation/foundationpose/index.html
- NVIDIA DOPE official: https://github.com/NVlabs/Deep_Object_Pose

### 4. Foundation / Zero-shot / Few-shot 연구 구현

| 구현 | 입력 | 사전 정보 | 학습/재학습 | 장점 | 한계 | 프로젝트 적합도 |
|---|---|---|---|---|---|---|
| FoundationPose | RGB-D, mask/bbox | CAD mesh 또는 reference images | test-time fine-tune 불필요 | model-based와 model-free를 모두 지원. ROS 버전은 Isaac ROS에 있음 | NVIDIA Source Code License, CUDA dependency, pose estimation compute 부담 | novel CAD object 1순위 |
| MegaPose | RGB, optional depth | CAD mesh, bbox | 재학습 없이 novel object | CAD가 있으면 빠르게 새 물체 적용 가능 | ROS2 직접 통합 필요, 연구 stack | FoundationPose 대안 |
| SAM-6D | RGB-D | CAD model, camera intrinsics | zero-shot | SAM 기반 segmentation + pose estimation | 연구 구현, GPU/모델 준비 필요 | 비교 POC |
| FoundPose | RGB | CAD model, rendered templates | training-free | DINOv2 feature 기반, unseen object용 | 공개 repo는 coarse pose pipeline 중심 | RGB-only CAD 후보 |
| OnePose | RGB video scan + query RGB | CAD 불필요, reference scan | object-specific training 불필요 | SfM model과 feature matching으로 arbitrary object 지원 | reference scan 구축 필요, low-texture 물체 취약 가능 | CAD 없는 물체 후보 |
| Gen6D | RGB reference images + query RGB | posed reference images | object model 불필요 | depth/mask 없이 unseen object pose 가능 | reference pose 회수 필요 | AR/검토용 |
| FS6D | few RGB-D support views | support view pose labels | extra training 불필요 | CAD 없이 few-shot novel object | support view label 확보 필요 | 연구 참고 |

주요 출처:

- FoundationPose: https://github.com/NVlabs/FoundationPose
- MegaPose: https://megapose6d.github.io/, https://github.com/megapose6d/megapose6d
- SAM-6D: https://github.com/JiehongLin/SAM-6D
- FoundPose: https://github.com/facebookresearch/foundpose
- OnePose: https://zju3dv.github.io/onepose/
- Gen6D: https://liuyuan-pal.github.io/Gen6D/
- FS6D: https://fs6d.github.io/

### 5. Object-specific Deep 6D Pose 연구 구현

| 구현 | 입력 | 특징 | 유지보수/도입성 | 프로젝트 적합도 |
|---|---|---|---|---|
| DOPE | RGB | known object detection + 6DoF pose, synthetic training pipeline, ROS1/Isaac ROS2 경로 | 새 물체는 학습 필요 | 고정 SKU면 가능 |
| PoseCNN | RGB, optional refinement | clutter scene용 end-to-end 6D pose. translation과 rotation을 분리 예측 | 오래된 CUDA/PyTorch 전제, symmetry 한계 언급 | 참고용 |
| DeepIM | rendered image와 observed image matching으로 pose refine | detector가 아니라 refinement module | 초기 pose 필요 | 보정 연구 참고 |
| DenseFusion | RGB-D | segmentation 이후 dense RGB-D feature fusion으로 6D pose | 오래된 dependency, segmentation 필요 | 참고용 |
| CosyPose | RGB, known 3D model | multi-view multi-object consistency, BOP 2020 winner | 원 repo는 maintenance 중단, 새 fork 확인 필요 | 참고용 |
| PVNet | RGB | pixel-wise voting으로 keypoint를 찾고 PnP로 pose 계산 | per-object 학습 필요 | keypoint 방식 참고 |
| GDR-Net / GDRNPP / GPose | RGB/RGB-D 계열 | BOP challenge 강자. GDR-Net은 공식 구현, GDRNPP/GPose는 확장 계열 | BOP dataset/training 전제 큼 | benchmark 참고 |
| ZebraPose | RGB | surface code를 예측하고 PnP로 pose 산출, ICP refinement optional | per-object training, BOP 전제 | benchmark 참고 |
| Pix2Pose | RGB | object pixel의 3D coordinate regression + PnP/RANSAC | ROS Kinetic 등 오래된 stack | 참고용 |
| SSD-6D | RGB | older single-shot RGB 6D detector | inference 일부만 공개, 오래됨 | 비권장 |

이 그룹은 성능 논문을 재현하거나 BOP 점수를 겨루는 데 의미가 크다. 현재 프로젝트처럼 “작은 직육면체의 pick pose를 안정적으로 publish”하는 목표에는 학습/데이터/운영 부담이 성능 이득보다 클 가능성이 높다.

주요 출처:

- DOPE: https://github.com/NVlabs/Deep_Object_Pose
- PoseCNN-PyTorch: https://github.com/NVlabs/PoseCNN-PyTorch
- DeepIM-PyTorch: https://github.com/NVlabs/DeepIM-PyTorch
- DenseFusion: https://github.com/j96w/DenseFusion
- CosyPose: https://github.com/yannlabb/cosypose
- PVNet: https://zju3dv.github.io/pvnet/
- GDR-Net: https://github.com/THU-DA-6D-Pose-Group/GDR-Net
- ZebraPose: https://github.com/suyz526/ZebraPose
- Pix2Pose: https://github.com/kirumang/Pix2Pose
- SSD-6D: https://github.com/wadimkehl/ssd-6d

### 6. Benchmark / Dataset / Evaluation Tooling

| 도구 | 역할 | 사용 시점 |
|---|---|---|
| BOP Toolkit | 6D object pose benchmark의 I/O, pose error, evaluation, rendering utility | 자체 detector를 공개 dataset 기준으로 비교할 때 |
| BOP datasets/challenges | LM, LM-O, YCB-V, T-LESS 등 표준 평가 | 논문 구현을 정량 비교할 때 |

현재 프로젝트의 현장 성능은 BOP metric보다 pick 성공률, center/yaw 안정성, robot approach clearance가 더 중요하다. 다만 6D pose 알고리즘을 교체할 경우에는 BOP Toolkit의 error metric을 내부 regression test로 일부 가져올 수 있다.

주요 출처:

- BOP Toolkit: https://github.com/thodan/bop_toolkit
- BOP benchmark: https://bop.felk.cvut.cz/

### 7. 상용 / 산업 SDK

| 제품 | 성격 | 장점 | 한계 | 프로젝트 적합도 |
|---|---|---|---|---|
| MVTec HALCON | 3D box finder, surface-based matching, shape-based 3D matching, deep 3D matching | 산업용 기능 폭이 넓고 문서화가 잘 되어 있음 | 상용 라이선스, ROS2 통합 별도 | 산업 수준 bin picking 후보 |
| Mech-Mind Mech-Vision | camera + vision software + robot integration suite | box pose 생성, hand-eye calibration, robot guidance workflow 제공 | 전용 장비/소프트웨어 전제 | turnkey 대안 |
| Pickit 3D | robot vision solution | 랜덤 위치 물체 pick/place 솔루션 | SDK보다 제품군 성격, 비용 검토 필요 | 상용 대안 |
| Zivid SDK | 3D camera SDK, point cloud acquisition, ROS/Python/C++ 지원 | 고품질 point cloud 기반 perception stack 구성 가능 | object pose estimation 자체보다는 센서/point cloud SDK | 카메라 교체/고품질 cloud 후보 |

주요 출처:

- HALCON 3D matching: https://docs.mvtec.com/hdevelopevo/25.05.0.2-preview/content/reference/operators/toc_3dmatching.html
- Mech-Mind box pose guide: https://docs.mech-mind.net/1.5/en-GB/SoftwareSuite/MechMindQuickStart/FirstApplication/MechVisionObtainPose/MechVisionObtainPose.html
- Zivid SDK: https://www.zivid.com/zivid-sdk
- Pickit 3D: https://www.pickit3d.com/en

## 현재 프로젝트 관점의 추천

### 단기

현재 detector를 유지하고 다음 항목을 더 강화한다.

- `/vision/pick_pose`의 yaw 안정성은 이미 temporal filter와 yaw deadband/EMA로 다루고 있으므로, 새 library보다 reject reason, point count, center/yaw std 기록을 더 축적한다.
- 60x40x20mm box에서는 CAD matching보다 expected size prior + PCA + table/ROI filtering이 해석 가능하고 빠르다.
- tag 기반 pose는 실제 pick 대상에는 붙이지 말고, calibration fixture 또는 smoke test 기준물로만 사용한다.

### 중기 POC

대상 물체가 박스 외 형상으로 확장되면 두 갈래로 POC를 나눈다.

1. Geometry POC: Open3D 또는 PCL로 segmented object cloud와 CAD/model cloud를 registration한다. 초기 segmentation은 현재 ROI/table/clustering을 재사용한다.
2. Deep POC: NVIDIA GPU가 있는 환경에서 Isaac ROS FoundationPose를 실행해 CAD mesh + RGB-D + bbox/mask 입력으로 pose를 받는다. ROS2 `vision_msgs/Detection3DArray`를 `/vision/pick_pose` 변환 adapter로 연결한다.

### 비추천

현 단계에서는 PVNet, PoseCNN, DenseFusion, GDR-Net, ZebraPose, Pix2Pose를 새로 학습해 운영 파이프라인에 넣는 것은 비추천한다. 물체 종류가 고정되어 있고 dataset 구축 시간이 충분한 경우에만 검토한다.

## 도입 후보별 체크리스트

### Open3D/PCL POC

- CAD mesh 또는 sampled model cloud 준비
- 현재 detector의 ROI/table/clustering 결과를 object-only cloud로 저장
- global registration 후 ICP refinement
- pose 결과를 `base_link` 기준 `PoseStamped`로 변환
- center/yaw std, runtime, failure reason을 `rgbd_box_metrics`와 같은 방식으로 기록

### Isaac ROS FoundationPose POC

- NVIDIA GPU/Jetson, Isaac ROS 호환 Docker, ROS2 distro 확인
- object CAD mesh와 texture 준비
- RGB image, depth image, camera info, bbox/mask 입력 준비
- 출력 `Detection3DArray` frame과 hand-eye TF chain 확인
- pose estimation low-rate + tracking high-rate 구조가 current pick loop에 맞는지 확인

## 최종 판단

`omni_kit`의 현재 MVP에는 새 deep 6D pose library를 바로 넣기보다 기존 RGB-D geometry detector를 완성하는 것이 맞다. 라이브러리 조사의 실제 실행 후보는 Open3D/PCL geometry registration과 Isaac ROS FoundationPose 두 가지로 압축된다. Open3D/PCL은 현재 파이프라인을 크게 흔들지 않는 확장이고, FoundationPose는 CAD 기반 novel object로 넘어갈 때 가장 강한 후보이다.
