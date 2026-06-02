## Hand-to-eye calibration
> 아래 `sample guideline`에 따라 체커보드 샘플을 캡처해, 

### Sample Guideline
**good**
체커보드가 화면 밖으로 잘리지 않는다.
- 보드가 너무 작지 않고 corner가 선명하다.
- wrist yaw, pitch, roll 변화가 충분하다.
- 카메라와 보드 사이 거리, 좌우/상하 위치가 다양하다.
- 같은 자세를 반복하지 않는다.
- 로봇이 움직이는 중에 캡처하지 않는다.
- blur, 반사, 어두운 조명, 강한 그림자를 피한다.
- `/joint_states`가 stale이면 캡처 실패로 보고 ROS driver 상태를 먼저 확인한다.

**bad**
- board clipped: 체커보드 일부가 화면 밖으로 나간 이미지
- blur: 로봇 정지 전 또는 긴 노출로 corner가 흐린 이미지
- repeated pose: wrist와 target 위치가 거의 같은 샘플 반복
- too far: 체커보드가 작아 corner sub-pixel refinement가 불안정한 이미지
- detection failure: `15 x 7` inner corner 검출 실패
 - cv2 4.5.4와 system NumPy 1.21.5 조합으로 정리했다

 hand-eye checkerboard 해석은 프로젝트 기본값 15x7 / 0.0155 m를 먼저 적용하고, YAML 값을 그 위에 반영하며, `solve_hand_eye_calibration` CLI 인자가 최종 override가 되도록 갱신했다.

![[refs/image/sample_02_checkerboard_debug.png]]
![[refs/image/sample_23_checkerboard_debug.png]]
![[refs/image/sample_29_checkerboard_debug.png]]
`RMS`는 `Root Mean Square`(제곱평균제곱근: 오차들을 제곱해 평균낸 뒤 다시 제곱근을 씌운 값)입니다. 쉽게 말하면 “여러 샘플의 오차를 하나의 대표값으로 요약한 것”이고, 큰 오차를 더 강하게 반영합니다.

계산식은 대략 이렇습니다.

```text
RMS = sqrt((e1^2 + e2^2 + ... + en^2) / n)
```

여기서 `e`는 error(오차: 기대값과 실제값의 차이)입니다.

[BOARD의 68행](/home/ssafy/workspace/omni_kit/board/비전_기반_피킹_손목_장착_RealSense_hand_eye_보정_BOARD.md:68)에 있는 `RMS=1.622px`와 `RMS=0.517px`는 `reprojection error`(재투영 오차: 3D 체커보드 점을 카메라 이미지 위에 다시 투영했을 때, 실제 검출된 코너 위치와 얼마나 떨어졌는지)의 RMS입니다. `px`는 pixel(픽셀: 이미지의 한 칸 단위)입니다. 값이 낮을수록 카메라 보정 결과가 이미지 관측값과 더 잘 맞습니다.

문맥상 해석은 이렇습니다.

- `30-image temporary solve RMS=1.622px`: 30개 이미지 전체로 임시 보정했더니 평균적인 재투영 오차가 1.622픽셀이었습니다.
- `excluding >2px ... 23 samples with RMS=0.517px`: 재투영 오차가 2픽셀을 넘는 나쁜 샘플을 제외했더니 23개 샘플에서 RMS가 0.517픽셀로 크게 좋아졌습니다.
- [BOARD 74행](/home/ssafy/workspace/omni_kit/board/비전_기반_피킹_손목_장착_RealSense_hand_eye_보정_BOARD.md:74)의 `target translation RMS=0.005548 m`는 target translation(타깃 병진 이동: 체커보드 위치의 x/y/z 이동량) 오차가 약 5.5mm 수준이라는 뜻입니다.
- 같은 줄의 `target rotation RMS=0.7681 deg`는 target rotation(타깃 회전: 체커보드 자세의 기울기/방향) 오차가 약 0.77도 수준이라는 뜻입니다.

현재 최종 19개 샘플 기준 실제 YAML에서는 [reprojection RMS가 `0.46710881325630904 px`](/home/ssafy/workspace/omni_kit/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml:30)로 기록되어 있습니다. 즉, 최종 hand-eye calibration(핸드아이 보정: 로봇 손목의 `tool0` 좌표계와 카메라 좌표계 사이의 위치/자세 관계를 구하는 보정)은 이미지 기준 평균 오차가 약 0.47픽셀 수준입니다.
이 정도면 BOARD 흐름상 `1.622px -> 0.517px -> 최종 0.467px`로 샘플 정리를 통해 품질이 개선된 것으로 보면 됩니다.

**reprojection_error_px**

| 세트      | 데이터 위치                                                                                                                                           |     median |        p95 |        max |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ---------: | ---------: | ---------: |
| 30샘플    | [hand_eye_samples.yaml](/home/ssafy/workspace/omni_kit/omni_kit/private/hand_eye/field_002/hand_eye_samples.yaml:50)                             | `0.462 px` | `3.986 px` | `4.203 px` |
| 23샘플    | [hand_eye_samples_inliers_le2px.yaml](/home/ssafy/workspace/omni_kit/omni_kit/private/hand_eye/field_002/hand_eye_samples_inliers_le2px.yaml:50) | `0.428 px` | `0.847 px` | `1.364 px` |
| 최종 19샘플 | [hand_eye_calibration.yaml](/home/ssafy/workspace/omni_kit/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml:38)     | `0.441 px` | `0.847 px` | `0.847 px` |

해석하면, `median`은 30샘플 `0.462 px`에서 23샘플 `0.428 px`로 좋아졌고, 최종 19샘플에서는 `0.441 px`로 거의 비슷합니다. 즉 “전형적인 샘플 품질”은 처음부터 나쁘지 않았습니다.

반대로 `p95`와 `max`는 크게 좋아졌습니다. 30샘플의 p95가 `3.986 px`였는데 23샘플부터 `0.847 px`로 내려갔습니다. 이건 개선의 핵심이 “보통 샘플이 좋아졌다”기보다 “큰 오차를 내는 나쁜 샘플들이 제거됐다”는 쪽에 가깝습니다.

참고로 최종 19샘플에서 p95가 max와 같은 이유는 샘플 수가 작기 때문입니다. nearest-rank 방식에서는 19개 중 95% 위치가 19번째 값이어서, p95가 최댓값과 같아집니다.

**최종 결과**
translation=[-0.0328065932,-0.1025326543,0.0394406719] m, rotation_xyzw=[0.0088792566,-0.0018711593,0.0000023268,0.9999588279]이다.
## realsense DDS Brigde 구축
> 로봇팔 Hand-eye 구조에서, 로봇팔의 가동 범위를 확보하기 위해, 카메라와 제어 PC(티치 펜던트) 간의 거리가 멀어지게 된다. 카메라 데이터는 충분한 대역폭이 확보되어야 해서 주로 USB 3.0을 사용하게 되는데, USB는 신호 감쇠와 노이즈 문제로 일반적으로 5m 정도가 연장 한계로 본다. 이를 해결하기 위해 rs_DDS_bridge를 활용하여, 랜선을 통해 카메라 데이터를 제어 PC로 전송한다.

현재 D415 흐름은 아래처럼 정리됩니다.

  D415 --USB 3.x--> Jetson Orin Nano
       --DDS/UDP 유선망--> 제어 PC voice_robot-dev Docker
       --rs_client_bridge--> ROS 2 /camera/* 토픽
       --object detector--> /vision/pick_pose, /vision/pick_poses

  1. 물리 연결
  하드웨어 기준 문서는 Camera -> Jetson Orin Nano -> Hub -> PC 구조입니다. 즉 D415는 제어
  PC에 직접 꽂히지 않고, Jetson이 카메라 edge 장치 역할을 합니다. 기준: docs/
  HW_ARCHITECTURE.md:30

  현재 설정상 Jetson 유선 NIC(Network Interface Card, 네트워크 어댑터)는 enP8p1s0, IP는
  192.168.1.140/24입니다. 제어 PC는 같은 192.168.1.0/24망에 있고, 로컬 fact 기준 ROS PC 쪽
  IP는 192.168.1.102입니다. 설정 기준: omni_kit/config/network/realsense_bridge.yaml:1

  2. Jetson에서 D415를 DDS 장치로 재방송
  Jetson은 ROS 2(로봇 미들웨어)를 돌리는 쪽이 아니라, rs-dds-adapter만 실행합니다. DDS는
  Data Distribution Service의 줄임말로, 실시간 publish/subscribe 통신 미들웨어입니다.

  Jetson의 realsense-dds-adapter.service는 Python supervisor를 띄우고, supervisor는 먼저
  rs-enumerate-devices로 preflight(사전 점검)를 합니다. 여기서 조건은 D415 단일 연결, USB
  3.x, firmware(FW, 장치 펌웨어) 5.17.0.10입니다. 통과하면 rs-dds-adapter --domain-id 0을
  실행하고, 종료되면 5초 뒤 재시작합니다. 구현 위치: omni_kit/src/vision/realsense_bringup/
  realsense_bringup/rs_dds_adapter_supervisor.py:51

  현재 정상 경로는 예전 rs-server, pyrealsense2_net, TCP 8554를 쓰지 않습니다. 문서에도
  legacy(이전 방식)로 막혀 있습니다. 기준: scripts/setup/realsense/README.md:40

  3. 제어 PC Docker가 DDS remote D415를 직접 잡음
  제어 PC에서는 voice_robot-dev 컨테이너를 --network host로 띄웁니다. --network host는
  Docker가 호스트 PC의 네트워크를 그대로 쓰게 하는 옵션이라, DDS discovery(장치 발견)가
  Docker bridge에 막히지 않습니다. 기준: scripts/docker/README.md:57

  제어 PC의 Python 코드는 DDS-enabled pyrealsense2를 import합니다. pyrealsense2_net은 프로
  젝트에서 deprecated(폐기 예정/사용 금지) 처리되어 있습니다. PC client는 Jetson
  192.168.1.140으로 가는 로컬 인터페이스 IP를 자동 계산해 DDS UDP(User Datagram Protocol,
  연결 없는 네트워크 전송) whitelist에 넣습니다. 구현 위치: omni_kit/src/vision/
  realsense_bringup/realsense_bringup/network_device.py:60

  그 다음 DdsDeviceSession이 rs.context({"dds": ...})를 만들고, remote D415를 discovery한
  뒤 pipeline.start()와 wait_for_frames()까지 확인합니다. color/depth stream은 설정상 둘 다
  848x480@30입니다. 구현 위치: omni_kit/src/vision/realsense_bringup/realsense_bringup/
  network_device.py:302

  4. rs_client_bridge가 ROS 2 토픽으로 변환
  제어 PC 안의 rs_client_bridge 노드가 DDS frame bundle을 받아 표준 sensor_msgs 메시지로
  publish합니다.

  현재 publish되는 주요 토픽은 다음입니다.

  - /camera/color/image_raw: RGB color image, rgb8
  - /camera/color/camera_info: color 카메라 내부 파라미터
  - /camera/depth/image_rect_raw: raw depth image, 16UC1
  - /camera/depth/camera_info: depth 카메라 내부 파라미터
  - /camera/depth/image_colorized: RealSense colorizer가 만든 보기용 depth image, rgb8
  - /camera/depth/color/points: color frame 기준 PointCloud2(ROS 점군 메시지)

  토픽 생성 위치: omni_kit/src/vision/realsense_bringup/realsense_bringup/
  rs_client_bridge.py:88

  QoS(Quality of Service, 메시지 전달 정책)는 sensor_data입니다. 즉 RViz나 detector도 best-
  effort(최신 센서 데이터를 우선하고 일부 손실을 허용하는 방식)에 맞춰 구독해야 합니다.

  5. depth 정렬과 PointCloud 생성
  bridge는 frame을 받을 때 depth를 color 기준으로 align(정렬)합니다. 그 뒤 point cloud는
  aligned depth, color intrinsics(카메라 내부 파라미터), depth scale을 사용해 직접 계산합니
  다. 각 점에는 x/y/z/rgb가 들어갑니다. 구현 위치: omni_kit/src/vision/realsense_bringup/
  realsense_bringup/rs_client_bridge.py:452

  PointCloud2는 최대 5Hz로 제한되어 있고, 별도 worker thread에서 최신 frame만 처리합니다.
  오래된 pointcloud 작업이 밀려서 image publish를 막지 않게 만든 구조입니다. 기준 설정:
  omni_kit/config/network/realsense_bridge.yaml:38

  6. 좌표계
  프레임 ID(frame ID, 좌표계 이름)는 설정상 다음입니다.

  - color: camera_color_optical_frame
  - depth: camera_depth_optical_frame
  - pointcloud: camera_color_optical_frame

  첫 frame에서 D415의 depth-to-color extrinsics(두 카메라 사이 외부 파라미터)를 읽으면 /
  tf_static에 camera_color_optical_frame -> camera_depth_optical_frame static TF(transform,
  좌표계 변환)를 1회 publish합니다. 구현 위치: omni_kit/src/vision/realsense_bringup/
  realsense_bringup/rs_client_bridge.py:287

  7. 비전 피킹 쪽 소비
  현재 PCL(Point Cloud Library, 점군 처리 라이브러리) detector는 /camera/depth/color/points
  를 구독합니다. 받은 PointCloud2를 base_link 기준으로 변환한 뒤 ROI(Region of Interest, 관
  심 영역), 테이블 제거, 클러스터링, 박스 검출을 거쳐 /vision/pick_pose, /vision/
  pick_poses, /vision/pick_debug_markers를 publish합니다. 구현 위치: omni_kit/src/vision/
  pcl_object_detector/src/pcl_box_detector_node.cpp:39

  즉 제어 PC 입장에서 “D415 데이터가 온다”는 것은 원시 USB frame이 직접 오는 게 아니라,
  Jetson이 DDS 장치처럼 재방송한 D415를 PC의 pyrealsense2가 remote camera로 열고, 그 결과를
  rs_client_bridge가 ROS 2 센서 토픽으로 재발행하는 구조입니다.

## Target_detection
RGB-D PointCloud2 기반
detector는 base_link 변환 후 ROI/table 필터, voxel downsample, Euclidean clustering, PCA yaw/short-axis grasp yaw를 계산해 /vision/pick_pose와 /vision/pick_debug_markers를 publish

### 기본 검출 방법
> pointcloud2 기반 블럭 검출 및 이미지 데이터를 통한 검증.

### Pointcloud2
현재 repo에서 `PointCloud2`는 detector가 만드는 게 아니라 `rs_client_bridge`가 만듭니다. 흐름은 **RealSense depth image(깊이 영상) + color image(컬러 영상) + camera intrinsics(카메라 내부 파라미터)** 를 이용해 각 depth pixel을 3D 점으로 역투영한 뒤, ROS2 `sensor_msgs/PointCloud2` 메시지로 포장하는 방식입니다.
뎁스카메라가 관찰하는 표면을 3D 모양으로 만들었다고 보면 됨.

원리는 이렇습니다.

1. RealSense D415가 depth frame(깊이 프레임)을 만듭니다. D415는 stereo depth(좌우 카메라 시차로 거리 계산) 기반이고, bridge 코드는 이 깊이 계산 자체는 직접 하지 않고 `pyrealsense2/librealsense`가 준 depth frame을 받습니다.

2. `rs.align(rs.stream.color)`로 depth를 color image 기준으로 맞춥니다. 즉 `/camera/depth/color/points`는 color pixel 좌표계에 정렬된 depth를 씁니다. 그래서 pointcloud frame도 설정상 `camera_color_optical_frame`입니다.

3. depth raw 값에 `depth_scale_m`을 곱해 meter 단위 `Z`를 만듭니다.

4. 각 유효 pixel `(u, v)`를 pinhole camera model(핀홀 카메라 모델, 카메라 투영을 단순 수식으로 표현한 모델)로 3D 점으로 바꿉니다.

```text
Z = depth_m[v, u]
X = (u - ppx) / fx * Z
Y = (v - ppy) / fy * Z
```

여기서 `fx`, `fy`는 focal length(초점거리), `ppx`, `ppy`는 principal point(영상 중심점)입니다. ROS optical frame(광학 좌표계) 기준으로 보통 `X=오른쪽`, `Y=아래`, `Z=앞쪽`입니다.

5. 같은 pixel의 RGB(빨강/초록/파랑 색상)를 `0xRRGGBB` 형태의 `uint32`로 packing(여러 byte를 하나의 정수로 묶기)합니다.

6. ROS2 `PointCloud2` 메시지에 다음 field(필드, 점 하나가 가진 데이터 항목)를 넣습니다.

```text
x   float32 offset 0
y   float32 offset 4
z   float32 offset 8
rgb uint32  offset 12
```

점 하나는 16 byte이고, invalid depth(0 또는 NaN)는 제외합니다. 이 repo 구현은 `height=1`, `width=N`으로 publish하므로 organized cloud(이미지 행/열 구조를 유지한 점군)가 아니라 unorganized cloud(유효 점만 일렬로 모은 점군)입니다.

관련 코드:
- depth/color frame 수신 및 align: [network_device.py](/home/ssafy/workspace/omni_kit/omni_kit/src/vision/realsense_bringup/realsense_bringup/network_device.py:312)
- pointcloud publish topic: [rs_client_bridge.py](/home/ssafy/workspace/omni_kit/omni_kit/src/vision/realsense_bringup/realsense_bringup/rs_client_bridge.py:114)
- PointCloud2 메시지 구성: [rs_client_bridge.py](/home/ssafy/workspace/omni_kit/omni_kit/src/vision/realsense_bringup/realsense_bringup/rs_client_bridge.py:452)
- pixel-to-3D 변환 수식: [rs_client_bridge.py](/home/ssafy/workspace/omni_kit/omni_kit/src/vision/realsense_bringup/realsense_bringup/rs_client_bridge.py:479)

정리하면, `/camera/depth/color/points`는 “컬러 영상에 맞춰진 depth pixel 하나하나를 카메라 내부 파라미터로 3D 좌표로 역산하고, 해당 pixel 색까지 붙인 ROS2 점군 메시지”입니다.

 1. /camera/depth/color/points의 PointCloud2를 입력으로 받고, tf2_ros/tf2_sensor_msgs로
     base_link 기준 좌표계로 변환합니다.
  2. sensor_msgs_py.point_cloud2.read_points로 XYZ 점을 읽습니다.
  3. NumPy로 finite point 필터, ROI(관심 영역) 필터, table clearance(테이블 위 여유 높이)
     필터를 적용합니다.
  4. 자체 voxel grid downsampling(복셀 격자 단위로 점을 줄이는 방식)을 합니다. 구현은
     np.floor, np.unique 기반입니다.
  5. 자체 Euclidean clustering(거리 기준 군집화)을 합니다. PCL의 EuclideanClusterExtraction
     이 아니라, spatial hash grid(공간 격자 해시)와 BFS(너비 우선 탐색)로 구현된
     euclidean_clusters()입니다.
  6. 각 cluster에 대해 PCA(Principal Component Analysis, 주성분 분석)를 수행합니다. XY 공분
     산 행렬을 만들고 np.linalg.eigh로 eigenvalue/eigenvector(고유값/고유벡터)를 구해 long-
     axis yaw(긴 축 회전각), confidence(신뢰도), 크기, 중심을 계산합니다.
  7. expected_box prior(알려진 박스 크기 사전정보, 기본 60x40x20mm)와 support height
     snap(테이블 0mm 또는 지그 16mm 높이에 맞추는 보정)을 적용합니다.
  8. image assist(이미지 보조 검출)는 계속 켜져 있습니다. OpenCV cv2로 HSV mask(색상 범위
     마스크), morphology open/close(노이즈 제거/구멍 메움), findContours, minAreaRect를 사
     용하고, pointcloud 후보와 image contour를 projection overlap(3D 점 투영이 contour 안에
     들어가는 비율)로 매칭합니다.
  9. yaw는 pointcloud PCA yaw와 image contour yaw를 weighted axis mean(축 방향 가중 평균)으
     로 fusion(융합)합니다.
  10. --disable-pnp-correction 때문에 pnp_correct_detection()은 바로 반환하고, OpenCV
     solvePnPRansac/SOLVEPNP_IPPE 기반 x/y/yaw 교체는 사용하지 않습니다.

### PCL
> Pointcloud2 처리 방식을 PCL에 존재하던 함수들로 처리하려 하였으나. Depth 값이 흔들려서 크게 도움 되지 않았다.

PCL(Point Cloud Library, 3D 점군 처리 C++ 라이브러리)을 적용한다는 건 여기서는 `--detector-backend pcl`로 `pcl_object_detector/pcl_box_detector`를 쓰는 의미입니다. 입출력 토픽은 거의 그대로라 downstream(뒤쪽 로봇 제어 흐름)은 유지됩니다.

달라지는 핵심은 이겁니다.

| 항목 | 기본 Python backend | PCL backend |
|---|---|---|
| 실행 노드 | `object_detector/rgbd_box_detector` | `pcl_object_detector/pcl_box_detector` |
| 구현 언어 | Python + NumPy | C++ + PCL + Eigen |
| 입력 | `/camera/depth/color/points` | 동일 |
| 출력 | `/vision/pick_pose`, `/vision/pick_poses`, marker | 동일 |
| voxel downsample | 자체 NumPy 구현 | `pcl::VoxelGrid` |
| clustering | 자체 Euclidean clustering | `pcl::EuclideanClusterExtraction` + `pcl::search::KdTree` |
| yaw 추정 | PCA(주성분 분석) + image yaw fusion | PCA + PCL OBB(Oriented Bounding Box, 회전 경계 박스) |
| outlier 제거 | Python backend에서는 `yaw_estimation.outlier_filter` 미사용 | `pcl::RadiusOutlierRemoval`로 yaw 계산 전 sparse outlier 제거 |
| image assist | 사용: HSV contour, image/point yaw fusion | 사용 안 함 |
| PnP 보정 | OpenCV `solvePnPRansac` 가능 | 사용 안 함 |

즉 PCL을 켜면 pointcloud 처리 자체가 더 “정통 PCL 방식”으로 바뀝니다. 특히 cluster는 KdTree(공간 검색 트리) 기반 Euclidean clustering으로 묶고, yaw(회전각)는 PCA뿐 아니라 PCL OBB도 같이 계산합니다. 두 yaw가 약 5도 안에서 맞으면 평균해서 안정화하고, 많이 다르면 expected box(알려진 박스 크기)와 더 잘 맞는 쪽을 고릅니다.

대신 중요한 손실도 있습니다. PCL backend는 color image를 보지 않습니다. 그래서 HSV mask(색상 범위 마스크), OpenCV contour(윤곽선), pointcloud/image yaw fusion(점군과 이미지 회전각 융합), `solvePnPRansac` 보정이 모두 빠집니다. 따라서 `--detector-backend pcl`을 쓰면 `--disable-pnp-correction`은 사실상 의미가 없습니다.

정리하면:

- **PCL 적용 장점**: C++/PCL 기반이라 점군 처리 성능과 표준성이 좋고, `VoxelGrid`, `EuclideanClusterExtraction`, `RadiusOutlierRemoval`, `MomentOfInertiaEstimation` 기반 OBB yaw 덕분에 sparse noise(드문드문 튀는 점)와 edge noise(물체 가장자리 잡음)에 더 강할 수 있습니다.
- **PCL 적용 단점**: 이미지 보조가 빠져서 검은 블럭 contour가 선명한 상황에서는 Python backend보다 중심/yaw 보정력이 떨어질 수 있습니다.
- **현재 시연 기준 판단**: color image assist와 PnP 보정까지 쓰려면 Python backend가 유리하고, 순수 pointcloud만으로 안정적인 geometry 검출을 보고 싶으면 PCL backend가 유리합니다.

### OPENCV Ransac
>OpenCV(영상 처리 라이브러리) RANSAC(Random Sample Consensus, 이상치를 걸
  러내며 모델을 추정하는 알고리즘)은 RGB-D(색상+깊이) 박스 검출의 “보정 단계”에 쓰입니다.
  기본 검출은 pointcloud(3D 점 구름) 기반이고, OpenCV RANSAC은 검출된 후보의 x/y 중심과
  yaw(z축 회전각)를 이미지 윤곽선으로 다시 맞추는 역할.

 어떻게 적용됐는지
  1. 카메라 color image를 OpenCV HSV(색상, 채도, 명도 색공간) mask로 필터링합니다. 현재 기
     본값은 검은 블럭용 HSV 범위입니다.
  2. cv2.findContours()와 cv2.minAreaRect()로 박스처럼 보이는 contour(윤곽선)의 회전 사각형
     을 찾습니다.
  3. pointcloud 기반 후보를 이미지에 투영해 contour와 얼마나 겹치는지 계산합니다.
  4. 후보가 정해지면, known box prior(사전에 알고 있는 박스 치수)인 60 x 40 x 20mm의 상면
     네 꼭짓점을 3D object point로 만들고, 이미지 contour의 회전 사각형 네 꼭짓점을 2D
     image point로 둡니다.
  5. 이 3D-2D 대응점을 cv2.solvePnPRansac()에 넣어 PnP(Perspective-n-Point, 3D 점과 2D 이미
     지 점 대응으로 자세를 추정하는 문제) pose를 구합니다.
  6. 성공하면 기존 pointcloud/PCA(주성분 분석) 기반 결과의 x/y 중심과 yaw를 PnP 결과로 교체
     합니다. 단, z와 pick height(집기 높이)는 depth/support snapping 결과를 유지합니다.