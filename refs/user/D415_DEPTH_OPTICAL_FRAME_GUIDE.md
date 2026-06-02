# RealSense D415 Depth와 Optical Frame 이해 가이드

이 문서는 RealSense D415가 거리(depth)를 추정하는 원리와, depth pixel을
`camera_color_optical_frame` 기준 3D 점으로 바꾸는 공식을 이해하기 위한 가이드다.
Hand-eye calibration을 이해하기 전에 카메라가 어떤 좌표의 3D 점을 만드는지 확인하는
목적으로 사용한다.

## 한 줄 요약

D415는 stereo 방식으로 각 픽셀의 depth `Z`를 추정하고, camera intrinsics
`fx`, `fy`, `cx`, `cy`를 사용해 픽셀 `(u, v)`를 카메라 기준 3D 점 `(X, Y, Z)`로
되돌린다.

```text
pixel (u, v) + depth Z
        ↓
camera optical frame 기준 3D point (X, Y, Z)
```

## 전체 흐름

```mermaid
flowchart TD
  Stereo["Left IR image + Right IR image"] --> Match["같은 표면점 찾기<br/>stereo matching"]
  Match --> Disp["disparity 계산"]
  Disp --> Depth["depth Z 계산<br/>Z = fx * B / disparity"]
  Depth --> Deproject["pixel + depth를 3D 점으로 변환<br/>X = (u - cx) * Z / fx<br/>Y = (v - cy) * Z / fy"]
  Deproject --> Cloud["pointcloud 생성<br/>camera optical frame 기준"]
```

핵심은 두 단계로 나눠서 보는 것이다.

| 단계 | 입력 | 출력 | 사용하는 값 |
|------|------|------|-------------|
| stereo depth 추정 | left/right IR image | depth `Z` | `B`, `disparity`, `fx` |
| pixel deprojection | pixel `(u, v)`, depth `Z` | 3D point `(X, Y, Z)` | `fx`, `fy`, `cx`, `cy` |

## D415는 화면의 모든 점까지 거리를 재는가

거의 맞지만 더 정확히는 다음과 같다.

> D415 depth 센서가 보는 각 픽셀 방향에서, 가장 먼저 만나는 실제 표면까지의 깊이값을
> 추정한다.

| 표현 | 정확도 | 설명 |
|------|--------|------|
| 화면에 잡히는 점까지 거리를 잰다 | 대체로 맞음 | 직관적인 설명으로는 충분하다 |
| 각 depth pixel마다 표면까지의 depth를 추정한다 | 더 정확함 | 실제 출력은 depth image다 |
| RGB 이미지의 모든 픽셀에 항상 depth가 있다 | 틀릴 수 있음 | 정렬, 가림, 반사, 투명 물체 때문에 빈 값이 생길 수 있다 |

## Depth와 직선거리의 차이

D415의 depth 값은 보통 카메라 중심에서 점까지의 완전한 직선거리라기보다
**camera optical frame의 Z축 방향 깊이**로 이해하는 것이 좋다.

```text
camera optical frame

            점 P(X, Y, Z)
              *
             /
            /
           /
          o----------------> Z+
       camera

depth = Z축 방향 깊이
```

점이 이미지 중심에서 멀리 떨어져 있으면 실제 직선거리 `range`는 `Z`보다 조금 더 길다.

```text
range = sqrt(X^2 + Y^2 + Z^2)
depth = Z
```

대부분의 pointcloud와 3D 복원에서는 `depth = Z`를 사용해 `(X, Y, Z)`를 만든다.

## Camera Optical Frame이란

ROS optical frame은 이미지 좌표계와 맞추기 위해 다음 축 방향을 사용한다.

| 축 | 방향 | 이미지에서의 의미 |
|----|------|-------------------|
| `X+` | 카메라 기준 오른쪽 | pixel `u` 증가 방향 |
| `Y+` | 카메라 기준 아래쪽 | pixel `v` 증가 방향 |
| `Z+` | 카메라가 바라보는 앞쪽 | depth 증가 방향 |

```mermaid
flowchart LR
  C((camera<br/>optical frame))
  C --> X["X+<br/>image right"]
  C --> Y["Y+<br/>image down"]
  C --> Z["Z+<br/>forward"]
```

이미지 pixel 좌표는 왼쪽 위가 원점이다.

```text
image pixel coordinate

(0, 0)
  o----------------------> u
  |
  |
  |
  v
```

따라서 optical frame에서 `Y+`가 아래쪽인 것은 이미지의 `v` 증가 방향과 맞추기 위한
약속이다. 로봇의 `base_link`처럼 `Z+`가 위쪽이라는 뜻이 아니다.

## `cx`, `cy`는 무엇인가

`cx`, `cy`는 principal point다. 렌즈 중심축이 이미지 평면에 닿는 픽셀 위치라고 보면 된다.

```text
image plane

(0, 0)
  o----------------------> u
  |
  |             principal point
  |                (cx, cy)
  |                  *
  v
```

| 값 | 의미 | 단위 |
|----|------|------|
| `cx` | principal point의 x pixel 좌표 | pixel |
| `cy` | principal point의 y pixel 좌표 | pixel |
| `u - cx` | 중심축에서 오른쪽으로 얼마나 떨어졌는지 | pixel |
| `v - cy` | 중심축에서 아래쪽으로 얼마나 떨어졌는지 | pixel |

예를 들어 `640 x 480` 이미지라면 `cx`, `cy`는 보통 `(320, 240)` 근처지만, 정확한 값은
항상 `/camera/color/camera_info` 또는 depth camera info에서 읽어야 한다.

## `fx`, `fy`는 무엇인가

`fx`, `fy`는 focal length를 pixel 단위로 표현한 값이다.

| 값 | 의미 | 단위 |
|----|------|------|
| `fx` | x축 방향 focal length | pixel |
| `fy` | y축 방향 focal length | pixel |

물리 렌즈의 초점거리 자체가 meter 단위로만 쓰이는 것이 아니라, 센서 pixel 크기까지 반영해
픽셀 단위의 초점거리로 표현된다. 카메라 모델 계산에서는 이 pixel 단위 값이 바로 사용된다.

## Pinhole Camera Model

카메라를 pinhole camera로 단순화하면 3D 점 `P = (X, Y, Z)`는 이미지 pixel `(u, v)`로
투영된다.

```mermaid
flowchart LR
  P["3D point<br/>P = (X, Y, Z)"] --> Project["projection<br/>pinhole camera model"]
  Project --> Pixel["image pixel<br/>(u, v)"]
```

투영식은 다음과 같다.

```text
u = fx * X / Z + cx
v = fy * Y / Z + cy
```

| 기호 | 의미 |
|------|------|
| `X` | camera optical frame 기준 오른쪽 방향 위치 |
| `Y` | camera optical frame 기준 아래쪽 방향 위치 |
| `Z` | camera optical frame 기준 앞 방향 깊이 |
| `u` | 이미지 가로 pixel 좌표 |
| `v` | 이미지 세로 pixel 좌표 |
| `fx`, `fy` | pixel 단위 focal length |
| `cx`, `cy` | principal point |

## Deprojection 공식이 나오는 과정

우리는 depth image에서 이미 `Z`를 알고 있고, pixel 좌표 `(u, v)`도 알고 있다. 따라서
투영식을 `X`, `Y`에 대해 풀면 된다.

```text
u = fx * X / Z + cx
u - cx = fx * X / Z
(u - cx) * Z = fx * X
X = (u - cx) * Z / fx
```

세로 방향도 똑같다.

```text
v = fy * Y / Z + cy
v - cy = fy * Y / Z
(v - cy) * Z = fy * Y
Y = (v - cy) * Z / fy
```

그래서 pixel과 depth를 3D 점으로 바꾸는 공식은 다음과 같다.

```text
X = (u - cx) * Z / fx
Y = (v - cy) * Z / fy
Z = depth
```

이 과정을 deprojection이라고 부른다.

## 직관적 예시

이미지 중심에 있는 pixel을 생각해 보자.

```text
u = cx
v = cy
```

그러면 다음이 된다.

```text
X = (cx - cx) * Z / fx = 0
Y = (cy - cy) * Z / fy = 0
Z = depth
```

즉 이미지 중심 pixel은 카메라 정면의 점이다.

```text
center pixel + depth Z
        ↓
(0, 0, Z)
```

오른쪽 아래에 있는 pixel은 다음처럼 해석된다.

| 조건 | 결과 | 의미 |
|------|------|------|
| `u > cx` | `X > 0` | 카메라 기준 오른쪽 |
| `v > cy` | `Y > 0` | 카메라 기준 아래쪽 |
| `Z`가 큼 | 더 멀리 있음 | 카메라 앞 방향으로 멂 |

## `B`와 `disparity`는 어디서 쓰는가

`B`와 `disparity`는 pixel을 3D 점으로 바꾸는 deprojection 공식에 직접 들어가지 않는다.
그 전에 depth `Z`를 만드는 stereo 단계에서 쓰인다.

```text
Left IR camera          Right IR camera
      o----------------------o
              baseline B
```

| 기호 | 의미 |
|------|------|
| `B` | 왼쪽 IR 카메라와 오른쪽 IR 카메라 사이 거리, baseline |
| `disparity` | 같은 실제 점이 좌우 이미지에서 보이는 pixel 위치 차이 |
| `fx` | stereo depth 계산에 쓰이는 pixel 단위 초점거리 |
| `Z` | 계산된 depth |

같은 실제 점이 left image와 right image에서 다른 `u` 위치에 보인다.

```text
disparity = u_left - u_right
```

가까운 점은 좌우 이미지에서 위치 차이가 크고, 먼 점은 위치 차이가 작다.

| 물체 거리 | disparity | 해석 |
|-----------|------------|------|
| 가까움 | 큼 | 좌우 카메라에서 많이 다르게 보임 |
| 멂 | 작음 | 좌우 카메라에서 거의 비슷하게 보임 |

Stereo depth의 기본 관계식은 다음과 같다.

```text
Z = fx * B / disparity
```

즉 `disparity`가 커지면 `Z`는 작아지고, `disparity`가 작아지면 `Z`는 커진다.

## 두 공식의 역할 비교

| 공식 | 목적 | 언제 쓰나 |
|------|------|-----------|
| `Z = fx * B / disparity` | stereo image에서 depth 계산 | D415 내부 또는 depth driver 단계 |
| `X = (u - cx) * Z / fx` | pixel의 3D X 좌표 계산 | depth image를 pointcloud로 바꿀 때 |
| `Y = (v - cy) * Z / fy` | pixel의 3D Y 좌표 계산 | depth image를 pointcloud로 바꿀 때 |
| `Z = depth` | 3D Z 좌표 지정 | depth image 값 사용 |

```mermaid
flowchart LR
  A["B + disparity + fx"] --> B["depth Z"]
  B --> C["pixel (u, v) + intrinsics"]
  C --> D["3D point (X, Y, Z)"]
```

## Pointcloud는 어떻게 만들어지는가

Depth image의 각 유효 pixel에 대해 deprojection을 반복하면 pointcloud가 된다.

```text
for each pixel (u, v):
  Z = depth_image[v, u]
  X = (u - cx) * Z / fx
  Y = (v - cy) * Z / fy
  point = (X, Y, Z)
```

```mermaid
flowchart TD
  DepthImage["depth image<br/>각 pixel에 Z 저장"] --> Loop["유효 pixel마다 deprojection"]
  Loop --> Points["3D points<br/>(X, Y, Z)"]
  Points --> PointCloud["pointcloud<br/>camera optical frame 기준"]
```

Depth 값이 없거나 신뢰도가 낮은 pixel은 pointcloud에 빠질 수 있다.

## Hand-Eye Calibration과의 연결

D415가 만든 pointcloud는 처음에는 카메라 좌표계 기준이다.

```text
camera_color_optical_frame 기준 point
```

로봇이 이 점을 사용하려면 `base_link` 기준으로 바꿔야 한다. 이때 hand-eye calibration으로
구한 `tool0 -> camera_color_optical_frame`가 필요하다.

```mermaid
flowchart LR
  CameraPoint["point in<br/>camera_color_optical_frame"] --> HandEye["T_tool0_camera<br/>hand-eye"]
  HandEye --> ToolPoint["point in<br/>tool0"]
  ToolPoint --> RobotTF["T_base_tool0<br/>robot TF/FK"]
  RobotTF --> BasePoint["point in<br/>base_link"]
```

변환 관계는 다음처럼 읽을 수 있다.

```text
p_base
= T_base_tool0 * T_tool0_camera * p_camera
```

따라서 D415 depth를 이해하는 것은 hand-eye calibration의 입력과 출력이 실제 3D 점에
어떻게 쓰이는지 이해하는 출발점이다.

## 체커보드 Target과 실제 물체의 차이

Hand-eye calibration에서 쓰는 체커보드 target과 실제 피킹 대상 물체는 X-Y 거리를 얻는
방식이 다르다.

| 대상 | X-Y 거리 정보 | 주 입력 | 핵심 계산 |
|------|---------------|---------|-----------|
| 체커보드 target | `square_size_m`로 미리 알고 있음 | color image, camera info | `solvePnP()` |
| 실제 박스 물체 | pointcloud의 3D 점 분포에서 계산 | `/camera/depth/color/points`, TF | clustering, PCA, 축별 max-min |
| color image overlay | 이미 계산된 3D box를 화면에 그림 | color image, camera info | projection |

체커보드는 실제 점 배치를 알고 있기 때문에 depth 없이도 pose를 풀 수 있다. 반면 실제 물체는
보정판처럼 각 점의 실제 배치를 미리 알 수 없으므로, depth가 만든 3D pointcloud를 사용한다.

```mermaid
flowchart TD
  Target["체커보드 target"] --> Known["square_size_m으로<br/>target X-Y 점 배치 생성"]
  Known --> PnP["color image corner와 맞춰<br/>solvePnP"]
  PnP --> TargetPose["T_camera_target"]

  Object["실제 박스 물체"] --> CloudInput["D415 pointcloud"]
  CloudInput --> BaseCloud["hand-eye TF로<br/>base_link 기준 변환"]
  BaseCloud --> Analyze["X-Y 점 분포 분석"]
  Analyze --> ObjectPose["물체 중심, 크기, yaw"]
```

## 실제 물체의 X-Y 거리 추정

실제 물체의 X-Y 거리는 RGB pixel 간 거리로 직접 재지 않는다. D415 pointcloud에 들어 있는
meter 단위 3D 점들을 `base_link` 기준으로 바꾼 뒤, 위에서 내려다본 X-Y 평면에서 점들의
퍼짐을 분석한다.

```text
pointcloud points in base_link:
  p0 = (x0, y0, z0)
  p1 = (x1, y1, z1)
  ...

X-Y 평면만 사용:
  q0 = (x0, y0)
  q1 = (x1, y1)
  ...
```

현재 `omni_kit`의 RGB-D box detector는 다음 순서로 물체를 찾는다.

```mermaid
flowchart TD
  Cloud["/camera/depth/color/points"] --> TF["TF 변환<br/>camera frame -> base_link"]
  TF --> Finite["NaN/inf 제거"]
  Finite --> ROI["ROI와 table height 필터"]
  ROI --> Voxel["voxel downsample"]
  Voxel --> Cluster["Euclidean clustering"]
  Cluster --> PCA["cluster X-Y covariance 분석"]
  PCA --> Axes["긴 축과 짧은 축 추정"]
  Axes --> Size["축별 projection max-min"]
  Size --> Prior["expected box prior 검증/보정"]
  Prior --> Pose["pick pose와 marker publish"]
```

### 축 방향 찾기

물체 위쪽 표면 또는 보이는 표면의 point cluster가 있다고 하자. Detector는 각 point의
`x, y`만 떼어내고 평균과 covariance를 계산한다.

```text
xy_mean = mean(points_xy)
centered_xy = points_xy - xy_mean
covariance = centered_xy^T * centered_xy
```

covariance의 eigenvector는 점들이 많이 퍼진 방향과 적게 퍼진 방향을 알려준다.

| 계산 결과 | 의미 |
|-----------|------|
| 큰 eigenvalue의 eigenvector | 물체의 긴 축 방향 |
| 작은 eigenvalue의 eigenvector | 물체의 짧은 축 방향 |
| `atan2(long_axis_y, long_axis_x)` | 물체가 X-Y 평면에서 돌아간 각도 |

```mermaid
flowchart LR
  Points["cluster points<br/>(x, y)"] --> Cov["covariance"]
  Cov --> Eig["eigenvectors"]
  Eig --> Long["long_axis"]
  Eig --> Short["short_axis"]
  Long --> Yaw["long_axis_yaw"]
```

### 길이와 폭 계산

긴 축과 짧은 축을 구한 뒤, 모든 점을 각 축에 투영한다.

```text
long_projection = points_xy dot long_axis
short_projection = points_xy dot short_axis
```

그 다음 각 축에서 최대값과 최소값의 차이를 구한다.

```text
observed_long_m  = max(long_projection)  - min(long_projection)
observed_short_m = max(short_projection) - min(short_projection)
observed_height_m = max(z) - min(z)
```

즉 실제 물체의 X-Y 거리 추정은 다음과 같다.

| 값 | 계산 | 의미 |
|----|------|------|
| `observed_long_m` | 긴 축 projection의 `max - min` | 관측된 긴 변 길이 |
| `observed_short_m` | 짧은 축 projection의 `max - min` | 관측된 짧은 변 길이 |
| `center_x, center_y` | 두 축의 중간값을 X-Y로 복원 | 관측된 물체 중심 |
| `yaw` | 긴 축 방향 각도 기반 | 물체 회전 방향 |

```text
X-Y point cluster

          short_axis
              ↑
              |
      * * * * | * *
    *         |     *
    *         +----------> long_axis
      * * * *   * *

long size  = long_axis 방향 max-min
short size = short_axis 방향 max-min
```

## 현재 `omni_kit` 구현 연결

현재 실제 물체 검출 구현은 `object_detector` 패키지의 RGB-D box detector 경로에 있다.

| 기능 | 파일 | 핵심 역할 |
|------|------|-----------|
| PointCloud2 subscribe | `rgbd_box_detector.py` | `/camera/depth/color/points` 수신 |
| pointcloud를 `base_link`로 변환 | `rgbd_box_detector.py` | TF lookup과 `do_transform_cloud()` 사용 |
| pointcloud를 `Nx3` 배열로 변환 | `rgbd_box_detector.py` | `x, y, z` 필드 읽기 |
| ROI/table/cluster/PCA 분석 | `box_detector.py` | 실제 detection 계산 |
| detector 설정 | `vision_config.py` | ROI, table height, expected box prior |
| color image overlay | `rgbd_box_monitor.py` | 3D box를 color image에 projection |

핵심 관계는 다음과 같다.

```mermaid
flowchart TD
  RealSense["RealSense D415"] --> PC["PointCloud2<br/>/camera/depth/color/points"]
  PC --> Detector["rgbd_box_detector"]
  Detector --> Base["cloud in base_link"]
  Base --> Box["detect_single_box"]
  Box --> PickPose["/vision/pick_pose"]
  Box --> Marker["/vision/pick_debug_markers"]

  Box --> Monitor["rgbd_box_monitor"]
  Monitor --> Overlay["color image overlay"]
```

Detector 안에서 크기 추정은 `box_detector.py`의 `_analyze_cluster()` 흐름으로 구현되어 있다.

| 코드 단계 | 수학적 의미 |
|-----------|-------------|
| `xy = points_xyz[:, :2]` | 3D point에서 X-Y만 사용 |
| `xy_mean = np.mean(xy, axis=0)` | point cluster 중심 근사 |
| `covariance = centered_xy.T @ centered_xy` | X-Y 점 분포 방향 계산 |
| `np.linalg.eigh(covariance)` | 긴 축/짧은 축 후보 계산 |
| `long_projection = xy @ long_axis` | 점들을 긴 축 위에 투영 |
| `short_projection = xy @ short_axis` | 점들을 짧은 축 위에 투영 |
| `long_max - long_min` | 관측된 긴 변 길이 |
| `short_max - short_min` | 관측된 짧은 변 길이 |

## Expected Box Prior

현재 구현은 완전히 임의의 물체 크기를 자유롭게 재는 detector라기보다, 알려진 박스 크기 prior를
함께 사용한다.

| 설정 | 의미 |
|------|------|
| `expected_box.length_m` | 예상 박스 긴 변 |
| `expected_box.width_m` | 예상 박스 짧은 변 |
| `expected_box.height_m` | 예상 박스 높이 |
| `planar_tolerance_m` | 관측된 X-Y 크기 허용 오차 |
| `min_observed_long_m` | 최소로 보여야 하는 긴 축 관측 길이 |
| `min_observed_short_m` | 최소로 보여야 하는 짧은 축 관측 길이 |
| `use_known_height_for_pose` | pose Z를 known height 기반으로 보정할지 여부 |

관측된 cluster가 expected box prior를 통과하면, 출력 dimension은 expected size로 보정된다.

```text
observed dimensions:
  long ~= pointcloud에서 계산
  short ~= pointcloud에서 계산
  height ~= pointcloud에서 계산

expected box prior 통과 후:
  dimensions = (expected_long_m, expected_short_m, expected_height_m)
```

이 방식은 작은 박스나 검은 물체처럼 pointcloud가 듬성듬성 잡히는 상황에서 안정성을 높인다.
대신 실제 물체 크기가 설정한 expected box와 다르면 detector가 reject할 수 있다.

## Color Image의 역할

실제 물체 X-Y 거리 계산 자체는 pointcloud 기반이다. Color image는 주로 사람이 보기 좋게
검출 결과를 화면에 그릴 때 사용된다.

```mermaid
flowchart LR
  Detection["3D box detection<br/>base_link 기준"] --> ToCamera["base_link -> camera frame"]
  ToCamera --> Project["camera intrinsics로 projection"]
  Project --> Overlay["color image에 bbox 표시"]
```

즉 color image는 검출 결과 확인에는 중요하지만, 현재 구현에서 실제 박스의 X-Y 길이를
계산하는 주 입력은 아니다.

## Depth가 불안정해지는 상황

Stereo 방식은 좌우 이미지에서 같은 표면점을 잘 찾아야 한다. 그래서 다음 상황에서는 depth가
비거나 튈 수 있다.

| 상황 | 왜 어려운가 | 현상 |
|------|-------------|------|
| 반짝이는 표면 | IR 패턴이나 표면 texture가 깨짐 | depth가 튐 |
| 투명 물체 | 실제 표면 위치가 애매함 | depth 없음 또는 잘못된 depth |
| 너무 어두운/밋밋한 표면 | 좌우 이미지 matching 단서 부족 | 구멍이 생김 |
| 물체 경계 | 한 pixel에 앞/뒤 표면이 섞임 | edge 주변 depth 오류 |
| 너무 가까움/너무 멂 | stereo 유효 범위 밖 | depth 없음 |
| motion blur | 좌우 image matching 불안정 | depth noise 증가 |

## 자주 헷갈리는 지점

| 질문 | 답 |
|------|----|
| `Z`는 카메라와 점 사이 직선거리인가? | 보통 optical frame의 앞 방향 깊이다. 직선거리는 `sqrt(X^2 + Y^2 + Z^2)`다. |
| `cx`, `cy`는 이미지 중심인가? | 이미지 중심 근처의 principal point다. 정확한 값은 camera info를 사용한다. |
| `fx`, `fy`는 mm 단위 초점거리인가? | 카메라 모델에서는 pixel 단위 focal length다. |
| `B`, `disparity`는 deprojection 공식에 왜 안 보이나? | 이미 depth `Z`를 만들 때 쓰였기 때문이다. |
| RGB pixel마다 항상 depth가 있나? | 아니다. 정렬과 센서 특성 때문에 depth가 비는 pixel이 생길 수 있다. |
| pointcloud 좌표는 처음부터 `base_link`인가? | 아니다. 처음에는 camera optical frame 기준이고, TF로 변환해야 한다. |
| 체커보드 target의 X-Y 거리는 어떻게 아나? | `square_size_m`로 미리 알고 있는 값을 사용한다. |
| 실제 물체의 X-Y 거리는 어떻게 아나? | pointcloud cluster의 X-Y 점 분포에서 긴 축/짧은 축 max-min으로 계산한다. |
| 실제 물체 크기 추정도 color image로 하나? | 현재 구현에서는 아니다. color image는 주로 overlay/debug에 쓰고, 크기 추정은 pointcloud 기반이다. |
| expected box prior는 왜 필요한가? | 관측 point가 부족하거나 표면 일부만 보일 때 known box 크기로 검출을 안정화하기 위해 사용한다. |

## 최종 정리

```text
D415 stereo:
  left/right IR image
  -> disparity
  -> depth Z

Camera deprojection:
  pixel (u, v) + depth Z + intrinsics
  -> camera optical frame point (X, Y, Z)

Hand-eye + robot TF:
  camera point
  -> base_link point

RGB-D box detector:
  base_link pointcloud
  -> ROI/table filtering
  -> clustering
  -> X-Y long/short axis estimation
  -> object center, size, yaw
```

가장 중요한 공식은 역할을 분리해서 기억한다.

| 기억할 공식 | 의미 |
|-------------|------|
| `Z = fx * B / disparity` | stereo로 depth 만들기 |
| `X = (u - cx) * Z / fx` | pixel을 3D X로 되돌리기 |
| `Y = (v - cy) * Z / fy` | pixel을 3D Y로 되돌리기 |
| `p_base = T_base_tool0 * T_tool0_camera * p_camera` | 카메라 점을 로봇 기준으로 바꾸기 |
| `long_size = max(p dot long_axis) - min(p dot long_axis)` | 실제 물체의 긴 축 길이 추정 |
| `short_size = max(p dot short_axis) - min(p dot short_axis)` | 실제 물체의 짧은 축 길이 추정 |
