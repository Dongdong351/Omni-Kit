# RGB-D Box Detector 파라미터 및 튜닝 가이드

이 문서는 `object_detector`의 RGB-D box detector와 OpenCV monitor가 사용하는
주요 파라미터를 정리한다. 기준 설정 파일은
`omni_kit/src/vision/object_detector/config/vision_picking.yaml`이다.

## 처리 흐름

```text
/camera/depth/color/points
  -> base_link TF 변환
  -> ROI/table 필터
  -> voxel downsample
  -> Euclidean clustering
  -> support top snap 및 support별 분석 밴드 선택
  -> PCA 기반 box yaw/크기 추정
  -> expected_box prior 보정
  -> color image HSV mask/contour와 후보 점수, yaw fusion, PnP center/yaw 보정
  -> temporal_filter 안정화
  -> /vision/pick_pose, /vision/pick_debug_markers, monitor overlay
```

현재 현장 관측 예시는 다음과 같다.

| 항목 | 값 | 해석 |
|------|----|------|
| monitor 상태 | `RGB-D Box: OK stable conf=0.66` | temporal filter가 stable 상태이며, planar confidence가 통과 기준보다 충분히 높다. |
| 관측 크기 | `60x40x20mm` | `expected_box` prior에 의해 최종 box dimension이 known size로 보정된 값이다. |
| 관측 point 수 | `points=215` | 작은 60x40x20mm 박스에서는 sparse하지만 현재 `min_cluster_points=30` 기준을 충분히 넘는다. |
| 최신 중심 예시 | `x=0.453m, y=0.022m, z=0.010m` | `base_link` 기준 box marker center다. 테이블 위면 10mm, 16mm 지그 위면 26mm로 support height에 맞춰 보정된다. |
| pick pose z 예시 | table `0.010m`, jig `0.026m` | 기본 detector config는 관측 상면 z를 테이블 위 또는 16mm 지그 위 후보로 snap한다. 중간 높이는 publish하지 않는다. |

`conf=0.66`은 낮은 값으로 보지 않는다. 이 값은 XY 평면에서 긴 축과 짧은 축이
얼마나 뚜렷한지를 PCA eigenvalue로 계산한 값이며, 현재 reject 기준은
`min_planar_confidence=0.35`다. 60x40mm 직사각형은 이상적인 관측에서도 대략
0.56 수준이 자연스럽기 때문에 0.66은 정상적인 통과 값이다.

## Frame 및 Topic

| 파라미터                           | 현재값                          | 역할                                                                      | 튜닝 영향                            | 주의점                                             |
| ------------------------------ | ---------------------------- | ----------------------------------------------------------------------- | -------------------------------- | ----------------------------------------------- |
| `base_frame`                   | `base_link`                  | detector가 pointcloud를 변환하고 pose/marker를 publish하는 기준 frame이다.           | 로봇 제어와 같은 기준 frame을 사용해야 한다.     | TF가 틀리면 검출 위치 전체가 틀어진다.                         |
| `tool_frame`                   | `tool0`                      | vision picking 설정에서 사용하는 tool frame 이름이다.                               | detector 자체의 box 계산에는 직접 영향이 작다. | downstream pick/place 로직과 frame 이름을 맞춘다.        |
| `camera_frame`                 | `camera_color_optical_frame` | monitor가 3D box를 color image에 projection할 때 쓰는 camera frame fallback이다. | overlay 위치 정합에 영향이 있다.           | 실제 `CameraInfo.header.frame_id`가 있으면 그 값이 우선된다. |
| `pointcloud_topic`             | `/camera/depth/color/points` | detector와 monitor가 구독하는 RGB-D PointCloud2 입력이다.                         | 입력 품질이 위치와 yaw 안정성을 가장 크게 좌우한다.  | publisher QoS는 sensor data best-effort로 맞춘다.    |
| `image_assist.image_topic`     | `/camera/color/image_raw`    | detector/monitor/metrics가 HSV mask와 contour를 계산할 color image 입력이다.      | 후보 선택과 yaw fusion 보조 신호다.             | image-only pose는 publish하지 않는다.                 |
| `image_assist.camera_info_topic` | `/camera/color/camera_info` | image contour를 camera ray로 역투영할 때 쓰는 intrinsic 입력이다.                 | contour yaw를 base frame yaw로 변환한다.       | pointcloud와 같은 color-aligned stream이어야 한다.     |
| `detector.pick_pose_topic`     | `/vision/pick_pose`          | 최종 pick pose를 publish하는 topic이다.                                        | downstream 로봇 제어 입력이다.           | frame은 `base_frame`이다.                          |
| `detector.debug_markers_topic` | `/vision/pick_debug_markers` | RViz용 box/arrow marker topic이다.                                         | 시각 검증과 디버깅에 사용한다.                | subscriber가 없으면 publish만 되고 화면에는 보이지 않는다.       |

## ROI 및 Table 필터

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `detector.roi.x_m` | `[-0.7, 0.7]` | `base_link` 기준 검출 허용 x 범위다. | 좁히면 주변 잡음과 다른 물체가 줄어든다. | 실제 pick workspace를 벗어나면 검출되지 않는다. |
| `detector.roi.y_m` | `[-0.7, 0.7]` | `base_link` 기준 검출 허용 y 범위다. | 좁히면 후보 cluster가 안정된다. | 카메라/로봇 배치가 바뀌면 재확인한다. |
| `detector.roi.z_m` | `[0.0, 1.2]` | `base_link` 기준 검출 허용 z 범위다. | 불필요한 상하단 point를 제거한다. | table 또는 물체 높이와 충돌하지 않게 둔다. |
| `detector.table_height_m` | `0.0` | table plane의 `base_link` 기준 z 높이다. | box center z 보정과 table 제거 기준에 영향이 있다. | 실제 table z가 다르면 depth point가 과도하게 제거될 수 있다. |
| `detector.table_clearance_m` | `0.010` | table height보다 10mm 높은 point만 사용한다. | 낮추면 작은 박스 point가 늘고, 높이면 table 잡음이 줄어든다. | 20mm 높이 박스에서는 너무 높게 잡으면 윗면 일부만 남는다. |

## Clustering 및 Yaw 추정

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `detector.voxel_size_m` | `0.002` | pointcloud를 2mm voxel로 downsample한다. | 작으면 detail이 남고, 크면 noise와 연산량이 줄어든다. | 너무 크게 잡으면 작은 박스 point 수가 줄어든다. |
| `detector.cluster_tolerance_m` | `0.035` | Euclidean clustering에서 같은 cluster로 묶을 최대 거리다. | 줄이면 주변 잡음과 분리되고, 늘리면 sparse point가 하나로 묶인다. | 너무 작으면 박스가 여러 cluster로 쪼개진다. |
| `detector.min_cluster_points` | `30` | 후보로 인정할 최소 downsampled point 수다. | 낮추면 sparse box 검출이 쉬워지고, 높이면 잡음 후보가 줄어든다. | 현재 현장 박스는 `points=215` 수준이라 기준을 충분히 넘는다. |
| `detector.max_cluster_points` | `20000` | 후보로 인정할 최대 point 수다. | 큰 배경/테이블 덩어리를 거르는 데 사용한다. | 너무 낮추면 실제 물체 cluster도 reject될 수 있다. |
| `detector.min_planar_confidence` | `0.35` | PCA 기반 planar confidence 최소값이다. | 올리면 더 직사각형다운 후보만 통과한다. | 흔들림 완화보다 검출 실패 증가 효과가 먼저 나타날 수 있다. |
| `detector.gripper_yaw_offset_rad` | `0.0` | PCA로 얻은 pick yaw에 더하는 gripper yaw 보정값이다. | gripper 접근 방향을 고정 보정할 때 사용한다. | 단위는 radian이다. |
| `detector.yaw_estimation.outlier_filter.enabled` | `true` | PCL backend에서 yaw 계산 전 sparse outlier를 제거한다. | edge 잡음이 PCA/OBB yaw를 끌고 가는 현상을 줄인다. | Python backend는 이 값을 사용하지 않는다. |
| `detector.yaw_estimation.outlier_filter.radius_m` | `0.006` | outlier 판단용 이웃 검색 반경이다. | 키우면 더 많은 점이 inlier가 된다. | 너무 작으면 정상 edge point도 제거될 수 있다. |
| `detector.yaw_estimation.outlier_filter.min_neighbors` | `3` | 반경 안 최소 이웃 수다. | 키우면 고립점 제거가 강해진다. | 너무 크면 sparse box가 원본 점군으로 fallback될 수 있다. |
| `detector.yaw_estimation.obb.enabled` | `true` | PCL OBB yaw와 PCA yaw를 함께 사용한다. | 두 추정값이 일치하면 평균 yaw로 안정화한다. | OBB는 Point Cloud Library의 회전 경계 박스 추정이다. |
| `detector.yaw_estimation.obb.max_agreement_rad` | `0.0872665` | PCA/OBB yaw를 같은 방향으로 볼 최대 차이다. | 기본값은 약 5도다. | 차이가 크면 expected box 크기 오차가 작은 yaw를 선택한다. |
| `detector.tf_timeout_sec` | `0.2` | pointcloud frame에서 `base_frame`으로 TF lookup을 기다리는 시간이다. | 늘리면 TF 지연에 관대해지고, 줄이면 callback 지연이 줄어든다. | TF가 불안정하면 callback failed 로그가 난다. |

support snap이 켜져 있으면 yaw 입력 점군도 선택된 support 높이에 맞춰 다시 고른다.
테이블 support는 `table_height_m + 0mm + table_clearance_m`보다 높은 점부터
20mm 박스 상면까지 사용하고, 16mm 지그 support는 26mm보다 높은 점부터 36mm
상면까지 사용한다. 상한에는 `support_snap_tolerance_m`만큼의 noise 여유가
추가되므로, 지그 위 박스에서는 10~16mm 지그 점이 x/y/yaw 계산에서 빠진다.
PCL backend는 이 band 안에서 yaw 계산용 sparse outlier를 제거한 뒤 PCA와 OBB yaw를
비교한다. x/y 중심과 box 크기 판정은 outlier filter 전 support band 점군을 사용한다.

## Expected Box Prior

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `detector.expected_box.length_m` | `0.06` | known box의 긴 변이다. | 최종 marker/pose dimension을 60mm로 보정한다. | 실제 물체가 다르면 prior mismatch로 reject될 수 있다. |
| `detector.expected_box.width_m` | `0.04` | known box의 짧은 변이다. | 최종 marker/pose dimension을 40mm로 보정한다. | `length_m`보다 작아도 내부에서 긴 변/짧은 변으로 정렬된다. |
| `detector.expected_box.height_m` | `0.02` | known box 높이다. | 최종 z dimension과 marker center z를 안정화한다. | `pick_z.use_expected_box_top=true`일 때만 pick pose z도 expected top 기준으로 고정된다. |
| `detector.expected_box.planar_tolerance_m` | `0.025` | 관측된 평면 크기가 expected size를 초과해도 허용할 오차다. | 늘리면 noisy 관측을 더 허용한다. | 너무 크면 다른 물체도 통과할 수 있다. |
| `detector.expected_box.min_observed_long_m` | `0.035` | 관측 cluster의 긴 변 최소값이다. | 낮추면 sparse top-surface 관측을 허용한다. | 너무 낮으면 작은 잡음 cluster가 통과할 수 있다. |
| `detector.expected_box.min_observed_short_m` | `0.015` | 관측 cluster의 짧은 변 최소값이다. | 낮추면 가려진 박스도 통과하기 쉽다. | 너무 낮으면 yaw 안정성이 나빠질 수 있다. |
| `detector.expected_box.use_known_height_for_pose` | `true` | marker center z와 dimension z를 known height로 보정한다. | 작은 박스의 marker z 흔들림을 줄인다. | pick pose z는 기본적으로 관측 상면 z와 `detector.pick_z.top_offset_m`가 결정한다. |
| `detector.expected_box.partial_visibility.enabled` | `false` | expected box가 일부만 관측될 때 쓰는 완화 기준을 끈다. | Python backend 경로에서는 image assist와 full expected-box 기준을 우선한다. | PCL backend에서 sparse depth 블럭을 봐야 하면 명시적으로 켠다. |
| `detector.expected_box.partial_visibility.min_cluster_points` | 비활성 | partial 후보의 최소 downsampled point 수다. | `enabled=true`일 때만 기존 cluster point 기준보다 sparse한 edge 관측을 허용한다. | 기본값에서는 적용되지 않는다. |
| `detector.expected_box.partial_visibility.min_observed_long_m` | 비활성 | partial 후보의 긴 변 최소 관측값이다. | `enabled=true`일 때만 full 기준 `0.035`보다 잘린 박스를 더 허용한다. | 기본값에서는 적용되지 않는다. |
| `detector.expected_box.partial_visibility.min_observed_short_m` | 비활성 | partial 후보의 짧은 변 최소 관측값이다. | `enabled=true`일 때만 화면 외곽/가림으로 폭이 작게 보이는 상황을 허용한다. | 기본값에서는 적용되지 않는다. |
| `detector.expected_box.partial_visibility.min_planar_confidence` | 비활성 | partial 후보의 PCA planar confidence 최소값이다. | `enabled=true`일 때만 잘린 관측의 낮은 confidence를 제한적으로 허용한다. | 기본값에서는 적용되지 않는다. |

## Pick Z

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `detector.pick_z.top_offset_m` | `0.010` | 관측 또는 snap된 상면에서 아래로 내릴 pick z offset이다. | 늘리면 더 낮게 집고, 줄이면 상면 가까이 접근한다. | 너무 크면 테이블이나 지그에 가까워진다. |
| `detector.pick_z.top_percentile` | `0.95` | cluster z값 중 상면 후보로 쓸 percentile이다. | 높이면 더 위쪽 point를 따르고, 낮추면 outlier에 덜 민감하다. | support snap 전 관측 top 후보에만 적용된다. |
| `detector.pick_z.use_expected_box_top` | `false` | support snap이 없을 때 expected box top을 강제로 쓸지 정한다. | true면 항상 table 기준 20mm top으로 고정된다. | 현재는 support snap이 우선이라 false로 둔다. |
| `detector.pick_z.support_heights_m` | `[0.0, 0.016]` | 박스가 놓일 수 있는 support 높이 후보 목록이다. | table 또는 16mm 지그 중 가까운 높이로 z를 안정화한다. | 실제 지그 높이가 바뀌면 반드시 갱신한다. |
| `detector.pick_z.support_snap_tolerance_m` | `0.006` | 관측 top z가 후보 top z에서 벗어나도 허용할 거리다. | 키우면 흔들림에 관대하고, 줄이면 중간 높이를 더 엄격히 reject한다. | 후보 top은 `table_height_m + support_height + expected_box.height_m`이다. |

## Image Assist

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `image_assist.enabled` | `true` | pointcloud 후보와 color image contour를 동시에 사용한다. | edge partial 관측에서 후보 선택과 yaw 안정성을 보강한다. | 유효 depth/point가 없으면 pose를 publish하지 않는다. |
| `image_assist.hsv_masks[].name` | `black_block` | HSV mask 이름이다. | 추후 색상별 mask를 구분한다. | 현재 기본값은 검은색 블럭용이다. |
| `image_assist.hsv_masks[].lower` | `[0, 0, 0]` | OpenCV HSV 하한이다. | 어두운 픽셀 검출 민감도에 영향이 있다. | 조명이 어두우면 배경/그림자도 잡힐 수 있다. |
| `image_assist.hsv_masks[].upper` | `[179, 255, 80]` | OpenCV HSV 상한이다. | `V` 상한을 올리면 더 밝은 검은 물체를 포함한다. | false positive가 늘면 `V` 상한을 낮춘다. |
| `image_assist.min_contour_area_px` | `80.0` | contour 후보 최소 면적이다. | 작은 noise 제거에 직접 영향이 있다. | 너무 크면 edge에서 잘린 contour가 사라진다. |
| `image_assist.morph_kernel_px` | `5` | mask open/close kernel 크기다. | 점 noise와 구멍을 줄인다. | 너무 크면 작은 partial contour가 사라질 수 있다. |
| `image_assist.yaw_fusion.image_yaw_weight` | `0.8` | point PCA yaw와 image contour yaw를 섞을 때 image yaw의 기본 가중치다. | partial pointcloud에서 image yaw 영향이 커진다. | yaw disagreement는 후보 reject가 아니라 `yaw_confidence`로만 표시된다. |
| `image_assist.pnp_correction.enabled` | `true` | matched contour와 expected box top rectangle을 `solvePnPRansac`으로 맞춰 후보 x/y center와 yaw를 교체한다. | contour가 선명할 때 PCA yaw 흔들림과 center bias를 줄인다. | 유효 pointcloud 후보와 `expected_box`가 있어야 적용된다. |
| `image_assist.pnp_correction.center_axes` | `xy` | PnP center 보정 반영 축이다. | x/y 평면 중심만 영상 기반으로 교체한다. | z와 pick height는 기존 support snap 값을 유지한다. |
| `image_assist.pnp_correction.replacement_policy` | `aggressive` | PnP가 성공하면 기존 pointcloud/image yaw fusion보다 우선한다. | 영상 contour가 좋은 frame에서 보정 효과가 바로 반영된다. | contour가 잘못 잡히면 x/y/yaw가 contour를 따라갈 수 있다. |
| `image_assist.pnp_correction.ransac_reprojection_error_px` | `8.0` | RANSAC inlier 판단용 재투영 오차 기준이다. | 키우면 보정 성공률이 높고, 줄이면 엄격해진다. | 너무 크면 왜곡된 contour도 통과할 수 있다. |

후보 선택 점수는 yaw를 사용하지 않는다. geometry, image mask overlap, contour 품질로
블럭 후보를 고른 뒤, 선택된 후보의 yaw만 point PCA와 image contour를 axis-weighted
average로 fusion한다. 따라서 point와 image yaw가 크게 다르면 후보 자체는 유지되고
`yaw_confidence`가 낮게 보고된다.

PnP 보정이 켜져 있으면 yaw fusion 이후 matched contour의 `minAreaRect` 네 꼭짓점과
`expected_box`의 상면 네 꼭짓점을 대응시켜 각 `/vision/pick_poses` 후보의 x/y center와
yaw를 교체한다. 이 단계는 image-only pose를 만들지 않고, pointcloud geometry를 통과한
후보에만 적용된다. z와 `/vision/pick_pose`의 높이는 PnP tvec 대신 기존 depth/support snap
결과를 유지한다.

## Temporal Filter

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `detector.temporal_filter.enabled` | `true` | 선택된 검출 결과의 시간축 status를 계산한다. | `/vision/pick_pose`, `/vision/pick_debug_markers`, monitor overlay의 흔들림을 줄인다. | static lock 대기 중에는 `/vision/pick_pose`가 잠시 나오지 않을 수 있다. |
| `detector.temporal_filter.window_sec` | `3.0` | 평균에 사용할 detection history 시간 창이다. | 늘리면 안정성이 올라가고 반응이 느려진다. | 물체를 실제로 옮기거나 돌린 직후에는 출력 반응이 늦어진다. |
| `detector.temporal_filter.min_detections` | `5` | stable 판정 전 필요한 최소 detection 수다. | 늘리면 초기 출력이 늦어지고 안정성은 올라간다. | 너무 크게 잡으면 edge 위치에서 publish 시작이 늦어진다. |
| `detector.temporal_filter.max_position_jump_m` | `0.03` | 마지막 stable center와 3cm 이상 차이나면 history를 reset한다. | 갑작스러운 오검출을 끊는다. | 너무 작으면 정상적인 미세 변동에도 reset될 수 있다. |
| `detector.temporal_filter.hold_last_sec` | `1.0` | raw detection이 잠깐 사라질 때 마지막 stable 값을 유지하는 시간이다. | overlay와 pose flicker를 줄인다. | 너무 길면 물체를 치운 뒤에도 오래 남아 보인다. |
| `detector.temporal_filter.static_pose.enabled` | `true` | 정지한 블럭 pose를 lock한다. | lock 이후 `/vision/pick_pose`와 selected `/vision/pick_poses` 후보에 locked/refined pose를 publish한다. | lock 전 warming/settling 동안 raw pose publish를 보류한다. |
| `detector.temporal_filter.static_pose.settle_window_sec` | `0.5` | lock 전 정지 판정에 사용할 최근 detection 시간 창이다. | 늘리면 움직이는 중간 pose가 lock될 가능성이 줄고 시작은 늦어진다. | 화면 밖에서 들어오는 중에는 settling 상태가 길어질 수 있다. |
| `detector.temporal_filter.static_pose.settle_min_detections` | `3` | lock 전 필요한 최소 정지 detection 수다. | 늘리면 lock이 늦어지고 안정성은 올라간다. | 너무 크면 짧은 관측에서 pose가 나오지 않는다. |
| `detector.temporal_filter.static_pose.settle_position_tolerance_m` | `0.010` | lock 전 최근 center spread가 1cm 안이어야 한다. | 줄이면 이동 중 lock을 더 잘 막는다. | 너무 작으면 depth noise 때문에 계속 settling될 수 있다. |
| `detector.temporal_filter.static_pose.settle_yaw_tolerance_rad` | `0.17453` | lock 전 최근 yaw spread가 약 10도 안이어야 한다. | 줄이면 회전 중 lock을 더 잘 막는다. | PCA yaw가 흔들리는 위치에서는 lock이 늦어진다. |
| `detector.temporal_filter.static_pose.position_tolerance_m` | `0.015` | lock 후 locked pose 기준 1.5cm 안 detection만 같은 블럭으로 인정한다. | 기준 밖 오검출이 `/vision/pick_pose`에 반영되지 않는다. | 블럭을 실제로 밀어 새 위치에 두면 재선택이 필요하다. |
| `detector.temporal_filter.static_pose.yaw_tolerance_rad` | `0.17453` | lock 후 locked pose 기준 약 10도 안 yaw만 같은 블럭으로 인정한다. | 큰 yaw jump를 outlier로 막는다. | 블럭이 실제로 회전해 멈추면 재선택이 필요하다. |
| `detector.temporal_filter.static_pose.refinement.enabled` | `true` | lock 후 아주 작은 정상 관측을 locked pose에 조금씩 반영한다. | 초기 lock 오차를 천천히 줄인다. | 직접 덮어쓰지 않고 EMA로만 반영한다. |
| `detector.temporal_filter.static_pose.refinement.position_tolerance_m` | `0.003` | 3mm 안의 관측만 pose 미세 보정에 사용한다. | depth noise보다 작은 오차를 누적 보정한다. | 이 범위 밖 값은 같은 블럭이어도 last-seen만 갱신한다. |
| `detector.temporal_filter.static_pose.refinement.yaw_tolerance_rad` | `0.03491` | 약 2도 안의 yaw 관측만 pose 미세 보정에 사용한다. | 작은 yaw 오차만 천천히 줄인다. | 큰 yaw 변화는 refinement에 쓰지 않는다. |
| `detector.temporal_filter.static_pose.refinement.ema_alpha` | `0.1` | lock 직후 미세 보정 시작 alpha다. | 초반 lock 오차를 빠르게 줄인다. | 너무 크게 잡으면 lock pose가 raw noise를 따라간다. |
| `detector.temporal_filter.static_pose.refinement.min_ema_alpha` | `0.02` | 유효 refinement 반복 후 유지할 최소 alpha다. | 수렴 후에도 아주 느린 drift를 따라간다. | 너무 작으면 장시간 drift 반응이 느려진다. |
| `detector.temporal_filter.static_pose.refinement.ema_alpha_decay_rate` | `0.85` | 유효 refinement 1회마다 alpha에 곱하는 감소율이다. | lock 직후 빠르게 보정하고 이후 점점 안정화한다. | `1.0`이면 기존 고정 alpha와 같다. |
| `detector.temporal_filter.yaw_smoothing.enabled` | `true` | long-axis yaw 전용 후처리를 켠다. | OpenCV 초록 박스, RViz cube, `/vision/pick_pose` yaw를 함께 안정화한다. | ROS2/RealSense/OpenCV 기본 기능이 아니라 object_detector 자체 옵션이다. |
| `detector.temporal_filter.yaw_smoothing.deadband_rad` | `0.05236` | 마지막 안정 yaw와 새 yaw 차이가 이 값 이하면 yaw를 갱신하지 않는다. | 약 3도 이하 PCA 흔들림이 화면과 pose에 반영되지 않는다. | 너무 크면 실제 작은 회전도 무시된다. |
| `detector.temporal_filter.yaw_smoothing.ema_alpha` | `0.25` | deadband를 넘는 변화에서 새 yaw를 반영하는 EMA 계수다. | 새 yaw 25%, 기존 안정 yaw 75%로 섞어 급격한 edge 흔들림을 줄인다. | 너무 작으면 실제 회전에 늦게 따라가고, 너무 크면 smoothing 효과가 작아진다. |

## Monitor 및 Launch

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `config_file` | package share의 `config/vision_picking.yaml` | detector와 monitor가 함께 읽는 YAML 경로다. | 현장 설정 파일을 지정할 수 있다. | detector와 monitor가 같은 파일을 보게 해야 한다. |
| `launch_monitor` | `true` | OpenCV monitor node 실행 여부다. | false면 detector만 실행한다. | DISPLAY가 없으면 monitor는 비활성화된다. |
| `monitor_image_topic` | `/camera/color/image_raw` | monitor overlay의 color image 입력이다. | 화면 품질과 overlay 배경에 영향이 있다. | PointCloud2와 같은 카메라 stream이어야 한다. |
| `monitor_camera_info_topic` | `/camera/color/camera_info` | 3D box projection에 필요한 intrinsic 입력이다. | bbox 위치 정합에 영향이 있다. | image topic과 같은 camera_info를 사용한다. |
| `monitor_window_name` | `RGB-D Box Detector` | OpenCV 창 이름이다. | 기능 영향은 없다. | X11 창을 찾을 때 이 이름으로 확인할 수 있다. |
| `monitor_debug_grid` | `false` | OpenCV monitor color image 위에 점선 격자를 표시한다. | 화면 외곽에서 블럭 위치와 검출 실패 위치를 눈으로 나눠 볼 수 있다. | detector 추론과 `/vision/pick_pose`에는 영향이 없다. |
| `monitor_debug_grid_cols` | `8` | debug grid의 가로 구획 수다. | 현재 848x480 color stream에서는 약 106px 간격이다. | 실제 선 위치는 입력 이미지 크기에서 매 프레임 계산된다. |
| `monitor_debug_grid_rows` | `6` | debug grid의 세로 구획 수다. | 현재 848x480 color stream에서는 80px 간격이다. | 해상도가 바뀌어도 고정 픽셀값을 쓰지 않는다. |
| `monitor_debug_grid_labels` | `true` | 각 grid cell 좌상단에 `col,row` 좌표를 표시한다. | 외곽 블럭 실패 위치를 "6,0"처럼 기록하기 쉽다. | grid가 꺼져 있으면 표시되지 않는다. |
| `monitor_period_sec` | `0.2` | monitor가 cloud를 처리하는 최소 주기다. | 줄이면 화면 갱신이 빨라지고 CPU 사용이 늘어난다. | 현재 launch argument로는 노출되어 있지 않고 node 기본값만 있다. |
| `rgbd_box_metrics` | 별도 CLI | `ros2 run object_detector rgbd_box_metrics`로 실행하는 진단 노드다. | publish 없이 10초 샘플의 검출률, image assist state, reject reason, center/yaw 흔들림을 요약한다. | 튜닝용 도구이며 실제 `/vision/pick_pose`를 내보내지 않는다. |

화면 외곽 인식 디버깅 때는 monitor에만 격자를 켠다.

```bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml \
  monitor_debug_grid:=true \
  monitor_debug_grid_cols:=8 \
  monitor_debug_grid_rows:=6 \
  monitor_debug_grid_labels:=true
```

## Scan Pose

| 파라미터 | 현재값 | 역할 | 튜닝 영향 | 주의점 |
|----------|--------|------|-----------|--------|
| `scan_pose.name` | `PICK_READY` | vision picking 검출 전 기본 관측 자세 이름이다. | 카메라 시야와 hand-eye 검증 조건을 맞춘다. | 실제 안전 자세인지 현장 검증이 필요하다. |
| `scan_pose.status` | `requires_physical_validation` | scan pose 검증 상태 메모다. | 실행 로직에는 직접 영향이 작다. | 검증 전에는 안전 속도로 확인한다. |
| `scan_pose.joint_names` | UR5 6축 joint 이름 | joint position 순서를 명시한다. | named joint order 오류를 방지한다. | 6개 joint가 모두 있어야 한다. |
| `scan_pose.joint_positions_rad` | `[0, -1.5708, 1.5708, -1.5708, -1.5708, 0]` | `PICK_READY` joint 목표값이다. | 카메라 관측 각도와 robot clearance에 영향이 있다. | hand-eye calibration sample과 같은 조건으로 유지한다. |

## 개선 방향

| 우선순위 | 조정 대상 | 권장 방향 | 기대 효과 | trade-off |
|----------|-----------|-----------|-----------|-----------|
| 1 | `yaw_smoothing` | long-axis yaw에 deadband/EMA 적용 | 초록 박스 아래 edge, RViz marker, pick yaw 흔들림 감소 | 실제 회전에 대한 반응이 느려진다. |
| 2 | `rgbd_box_metrics` | 중앙/edge 위치별 10초 계측 | raw/stable yaw와 edge reject 원인을 분리 | 별도 진단 노드를 실행해야 한다. |
| 3 | `cluster_tolerance_m` | 기본 `0.035` 유지, 주변 잡음과 붙을 때만 `0.030` 검토 | cluster 품질 개선 | 이전 live sweep에서 `0.030`은 일부 실패했다. |
| 4 | `partial_visibility` | PCL backend를 명시 사용할 때 false positive가 늘면 기준 상향 | PCL backend의 sparse depth 블럭 검출 복구 | 일부 잡음 후보가 늘 수 있다. |
| 5 | ROI 조정 | 실제 작업 영역 기준으로 좁히기 | 주변 물체/배경 point 감소 | 실제 pick 영역을 벗어나면 검출되지 않는다. |

`min_planar_confidence`는 현재 바로 올리지 않는 편이 좋다. `conf=0.66`은 이미 충분한 통과
값이며, 기준을 올리면 흔들림 완화보다 검출 실패가 먼저 늘어날 가능성이 크다.

---
## 현재 파라미터 분석
### openCV 처리 결과
 /vision/pick_debug_markers 실제 출력 10초 샘플
  center_x std=0.68mm, range=2.93mm
  center_y std=0.38mm, range=1.74mm
  center_z std=0.00mm
  box size = 60x40x20mm 고정
  yaw std=5.42deg, range=19.21deg

  즉 박스 중심과 크기는 거의 안 흔들리고, 눈에 보이는 흔들림은 주로
  yaw, 즉 박스 회전각 흔들림입니다.

### yaw 흔들림 개선 방안
>파라미터 개선

`window_sec=3.0`은 static pose가 꺼진 rolling average 모드에서 yaw 흔들림 계산에 직접 효과가 있습니다. 현재 기본값은 static pose lock을 켜며, 선택된 블럭이 lock되면 temporal filter 결과가 `/vision/pick_pose`, `/vision/pick_debug_markers`, selected `/vision/pick_poses` 후보에 반영됩니다.

현재 출력이 대략 4Hz였으니:

```text
window_sec=3.0  -> 최근 약 12개 detection 평균
```

즉 rolling average 모드에서는 PCA가 프레임마다 ±몇 도 흔들릴 때 temporal status에서 평균된 후보를 확인할 수 있습니다. static pose 모드에서는 lock 전에는 publish를 보류하고, lock 후에는 locked/refined pose를 publish합니다.

`min_detections=5`는 steady-state 흔들림 자체보다는 “초기/리셋 직후 불안정 출력”을 줄입니다. filter가 최소 5개 detection을 모으기 전까지 stable output을 내지 않기 때문에, 처음 잡히는 순간이나 `max_position_jump_m` 때문에 history가 reset된 직후의 yaw 튐이 줄어듭니다. 이미 안정적으로 계속 잡힌 상태에서는 `window_sec`보다 영향이 작습니다.

**다른 튜닝 후보**
`cluster_tolerance_m: 0.035`
가장 중요한 raw yaw 후보입니다. PCA yaw는 cluster point 분포로 계산되므로, 주변 table noise나 다른 물체 point가 cluster에 붙으면 yaw가 흔들립니다. 주변 잡음과 붙는다면 `0.025~0.030`으로 줄이는 게 맞습니다. 반대로 박스 point가 sparse해서 cluster가 쪼개지면 현재값 유지 또는 증가가 필요합니다.

`table_clearance_m: 0.010`
20mm 박스에서 사용할 point를 늘리기 위해 10mm 기준을 사용합니다. table noise가 같이 들어오면 오히려 yaw가 나빠질 수 있으므로, edge 위치에서 `rgbd_box_metrics`의 point 수와 reject reason을 같이 봅니다.

`voxel_size_m: 0.002`
2mm downsample입니다. 너무 크면 작은 박스의 point 형상이 거칠어져 yaw가 흔들립니다. 현재 2mm는 이미 작아서 우선순위는 낮습니다. 더 낮추면 연산량 증가, noise 증가 가능성이 있습니다.

`min_cluster_points: 30`
현재 raw 샘플에서 point_count가 213~376 수준이라 이 값은 충분히 낮습니다. yaw 흔들림 개선용으로 올리는 값은 아닙니다. 너무 낮으면 noise cluster가 후보가 될 수 있고, 너무 높이면 sparse한 박스가 검출 실패합니다.

`min_planar_confidence: 0.35`
이건 “직사각형답지 않은 후보 reject” 기준입니다. 흔들림을 smoothing하지는 않습니다. 값을 올리면 불안정한 frame을 버릴 수는 있지만, 검출 끊김이 늘어서 temporal filter가 warming/held 상태를 반복할 수 있습니다. 현재 conf가 mean 0.67, min 0.54였으니 굳이 올린다면 `0.45` 정도가 상한 후보입니다. 바로 `0.6` 이상은 위험합니다.

`expected_box.planar_tolerance_m: 0.025`
관측된 평면 크기가 expected box보다 얼마나 커도 허용할지입니다. 다른 물체/잡음이 붙어서 큰 cluster가 통과한다면 줄일 수 있습니다. 예: `0.015~0.020`. 하지만 partial/noisy 관측 허용성이 줄어듭니다.

`expected_box.min_observed_long_m`, `min_observed_short_m`
너무 작은 partial cluster가 통과하면서 yaw가 흔들리면 올릴 수 있습니다. 예를 들어 short를 `0.015 -> 0.020`, long을 `0.035 -> 0.040`. 대신 가림이 있거나 point가 적으면 검출 실패가 늘어납니다.

`expected_box.partial_visibility`
카메라 화면 외곽이나 검은 블럭 depth 품질 때문에 point 수와 관측 폭이 작아지는
경우를 위한 완화 기준입니다. 현재 기본값은 꺼져 있으므로 일반 기준
`min_observed_long_m=0.035`, `min_observed_short_m=0.015`,
`min_planar_confidence=0.35`만 적용됩니다. PCL backend를 명시 사용하면서 edge
검출이 필요할 때만 켜고, 오검출 후보가 늘면 partial 기준을 올리거나 ROI를 좁힙니다.

`roi.x_m/y_m/z_m`
주변 물체나 배경 point가 ROI 안에 같이 들어오면 cluster 품질이 나빠집니다. 실제 pick 영역이 좁다면 ROI를 줄이는 게 가장 깨끗한 개선입니다. 특히 y 범위나 z 상한을 좁히는 게 효과적일 수 있습니다.

`max_position_jump_m: 0.03`
중심이 3cm 이상 튀면 history reset입니다. 지금 중심 흔들림은 mm 단위라 yaw 개선에는 거의 영향 없습니다. 오검출로 멀리 튀는 경우에만 관련 있습니다.

`hold_last_sec: 1.0`
검출이 잠깐 사라졌을 때 마지막 stable 값을 유지합니다. yaw smoothing보다는 flicker 방지용입니다. 검출 끊김이 잦으면 `1.5` 정도로 늘릴 수 있지만, 물체를 치워도 오래 남습니다.

**추천 순서**
1. 중복 실행 정리된 상태에서 다시 10초 샘플링
2. `rgbd_box_metrics`로 중앙/edge 위치별 10초 샘플링
3. stable yaw range가 여전히 크면 `yaw_smoothing.deadband_rad`와 `ema_alpha` 조정
4. PCL backend를 명시 사용하고 edge에서 false positive가 늘면 `partial_visibility`의 short/long/confidence 기준을 올려 후보 품질 확인하기
5. 주변 잡음이 의심되면 ROI를 실제 작업 영역으로 좁히기

현재 기본 실행은 Python backend와 image assist를 사용하고, partial visibility는 기본 비활성으로 둔다.
다음 현장 확인은 `rgbd_box_metrics`의 `image_assist_states`,
`yaw_confidence`, raw/stable yaw range를 중앙/edge 위치에서 비교하는 순서가 좋다.

## Yaw-Only PointCloud + Image Fusion

  ## Summary

  - block 후보 판단 점수에는 yaw agreement를 쓰지 않는다.
  - yaw 추정 단계에서만 pointcloud PCA yaw와 image contour yaw를 동시에 사용한다.
  - 최종 detection의 block 여부는 기존 geometry, expected box, point count, image mask
    overlap으로 판단하고, yaw는 선택된 후보의 자세 추정값으로 fuse한다.

  ## Candidate Selection

  - 후보 선택 점수에서 yaw 항목을 제거한다.

    total_score =
      0.50 * geometry_score +
      0.30 * overlap_score +
      0.20 * image_score

  - geometry_score: expected box size, PCA confidence, point count.
  - overlap_score: 3D candidate point projection이 image mask 안에 들어가는 비율.
  - image_score: contour area, rectangularity, aspect ratio.
  - yaw 차이가 크다는 이유만으로 block 후보를 reject하지 않는다.

  ## Yaw Fusion

  - 선택된 후보에 대해 두 yaw measurement를 만든다.
      - point_yaw: pointcloud cluster의 XY PCA long-axis yaw.
      - image_yaw: image contour minAreaRect long-axis를 camera ray로 역투영해 base-frame
        평면 yaw로 변환한 값.
  - 둘 다 180도 대칭 축으로 처리한다.

    fused_long_axis_yaw =
      0.5 * atan2(
        wp * sin(2 * point_yaw) + wi * sin(2 * image_yaw),
        wp * cos(2 * point_yaw) + wi * cos(2 * image_yaw)
      )

  - 가중치:

    wp = point_pca_confidence * point_count_score * point_shape_score
    wi = contour_rectangularity * contour_area_score * mask_overlap_score *
image_yaw_weight

  - 기본값:
      - image_yaw_weight: 0.8
      - point가 sparse하거나 partial이면 wp가 낮아지고 image yaw 영향이 커진다.
      - contour가 작거나 사각형성이 낮으면 wi가 낮아지고 point yaw 영향이 커진다.
  - yaw disagreement는 block 판정에는 쓰지 않고, yaw_confidence 진단값으로만 남긴다.

    yaw_confidence = norm(
      wp * [cos(2p), sin(2p)] + wi * [cos(2i), sin(2i)]
    ) / (wp + wi)
    값이 낮으면 두 yaw 근거가 충돌한다는 뜻이고, monitor/metrics에 표시한다.

  ## Output Behavior

  - center, z, dimensions는 depth/pointcloud 기반을 유지한다.
  - 최종 pick yaw만 fused_long_axis_yaw + pi/2 + gripper_yaw_offset_rad로 계산한다.
  - image가 없거나 stale이면 wi=0으로 두고 기존 pointcloud-only yaw와 동일하게 동작한다.
  - pointcloud가 있어야 pose를 publish한다. image-only pose publish는 하지 않는다.

  ## Test Plan

  - point yaw만 있을 때 기존 yaw와 동일한지 확인.
  - image yaw만 강한 partial case에서 fused yaw가 image 쪽으로 안정화되는지 확인.
  - point/image yaw가 모두 신뢰 가능할 때 axial weighted average가 되는지 확인.
  - yaw disagreement가 커도 block 후보가 reject되지 않고 yaw_confidence만 낮아지는지 확
    인.
  - 현장 검증은 중앙/edge 위치에서 stable yaw range와 yaw_confidence를 함께 본다.

  ## Assumptions

  - 현재 블럭은 검은색이며 이후 약 3개 색상까지 HSV mask list로 확장한다.
  - RealSense pointcloud는 color image 기준으로 align되어 있어 point projection과 image
    mask 결합이 가능하다.
****
