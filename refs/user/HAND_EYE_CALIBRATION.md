# Hand-Eye Calibration 이해 가이드

이 문서는 손목에 장착된 RealSense 카메라의 위치와 방향을 로봇 좌표계에 맞추는
hand-eye calibration을 이해하기 위한 가이드다. 실행 명령 위주의 상세 절차는
[SAMPLE_CAPTURE_GUIDE](../../docs/vision/SAMPLE_CAPTURE_GUIDE.md)를
함께 참고한다.

## 한 줄 요약

Hand-eye calibration은 **`tool0` 기준으로 카메라가 어디에, 어떤 방향으로 붙어 있는지**를
구하는 작업이다.

결과물은 다음 static TF 한 개다.

| 항목 | 값 | 의미 |
|------|----|------|
| parent frame | `tool0` | URDF/MoveIt 기준 로봇 말단 프레임 |
| child frame | `camera_color_optical_frame` | RealSense color optical frame |
| transform | `T_tool0_camera` | 카메라 pose를 `tool0` 기준으로 표현한 값 |
| publish 방식 | `/tf_static` | 보정 후 계속 고정되는 변환 |

```text
tool0  -- T_tool0_camera -->  camera_color_optical_frame
```

## 왜 필요한가

카메라는 물체를 `camera_color_optical_frame` 기준으로 본다. 하지만 로봇은 물체를
집기 위해 `base_link` 또는 로봇 작업 좌표계 기준 위치가 필요하다.

Hand-eye 값이 있으면 다음 변환 체인이 가능해진다.

```mermaid
flowchart LR
  Base["base_link"] --> Tool["tool0"]
  Tool --> Camera["camera_color_optical_frame"]
  Camera --> Object["detected object"]

  Base -. "로봇 FK / TF" .-> Tool
  Tool -. "hand-eye calibration" .-> Camera
  Camera -. "vision detection" .-> Object
```

즉 카메라가 본 물체 위치를 로봇이 움직일 수 있는 좌표계로 바꿀 수 있다.

## 좌표계 표기법

이 문서에서는 `T_A_B` 표기를 사용한다.

| 표기 | 읽는 법 | 의미 |
|------|---------|------|
| `T_A_B` | A 기준 B | B 프레임의 pose를 A 프레임 기준으로 표현한 transform |
| `p_A = T_A_B * p_B` | B 좌표를 A 좌표로 변환 | B 기준 점 `p_B`를 A 기준 점 `p_A`로 바꿈 |
| `T_B_A = inverse(T_A_B)` | 역변환 | A 기준 B를 B 기준 A로 뒤집음 |

4x4 homogeneous transform은 회전과 이동을 함께 담는다.

```text
T_A_B =
[ R_A_B  t_A_B ]
[ 0 0 0    1   ]
```

| 기호 | 크기 | 의미 | 단위 |
|------|------|------|------|
| `R` | 3x3 | rotation matrix | 없음 |
| `t` | 3x1 | translation vector | meter |
| `T` | 4x4 | rotation + translation | meter 포함 |

## 이번 보정에서 등장하는 transform

| Transform | 어디서 얻나 | 설명 |
|-----------|-------------|------|
| `T_base_tool0` | 로봇 joint state와 FK, 또는 ROS TF | 현재 로봇 자세에서 `tool0`가 `base_link` 기준 어디 있는지 |
| `T_camera_target` | 카메라 이미지, camera info, `solvePnP()` | 보정 타깃이 카메라 기준 어디 보이는지 |
| `T_tool0_camera` | hand-eye solver 결과 | 최종적으로 구하려는 카메라 장착 위치 |
| `T_base_target` | 위 세 값을 곱해서 계산 | 보정 타깃이 `base_link` 기준 어디 있는지 |

핵심 관계식은 다음 하나다.

```text
T_base_target
=
T_base_tool0 * T_tool0_camera * T_camera_target
```

보정 타깃은 테이블 위에 고정되어 있으므로, 로봇을 여러 자세로 움직여도
`T_base_target`은 거의 같아야 한다. Solver는 여러 샘플에서 `T_base_target`이 가장
일관되게 나오도록 `T_tool0_camera`를 찾는다.

```mermaid
flowchart TD
  Sample1["sample 1<br/>T_base_tool0_1<br/>T_camera_target_1"] --> Solve["hand-eye solve"]
  Sample2["sample 2<br/>T_base_tool0_2<br/>T_camera_target_2"] --> Solve
  SampleN["sample N<br/>T_base_tool0_N<br/>T_camera_target_N"] --> Solve
  Solve --> X["T_tool0_camera"]
  X --> Check["모든 샘플의 T_base_target 편차 확인"]
```

## 샘플 하나에 필요한 데이터

샘플 하나는 로봇 자세와 카메라 관측을 같은 순간에 묶은 기록이다.

| 데이터 | 예시 입력 | 용도 |
|--------|-----------|------|
| 로봇 joint 상태 | `/joint_states` | FK로 `T_base_tool0` 계산 |
| color image | `/camera/color/image_raw` | 체커보드 코너 검출 |
| camera intrinsics | `/camera/color/camera_info` | `solvePnP()`의 카메라 모델 |
| 보정판 실제 치수 | inner corner 수, square size | 이미지 점과 실제 3D 점 매칭 |

샘플을 찍는 동안 보정판은 움직이면 안 된다. 로봇만 다른 자세로 움직인다.

## `T_camera_target`는 어떻게 얻나

카메라는 2D 이미지만 제공하므로, 이미지에서 보정판의 특징점을 찾고 실제 보정판의 3D
좌표와 매칭해야 한다. OpenCV `solvePnP()`가 이 작업을 한다.

체커보드 예시는 다음과 같다.

```text
target frame의 실제 점:
corner_0 = (0, 0, 0)
corner_1 = (square_size, 0, 0)
corner_2 = (2 * square_size, 0, 0)
...

image에서 검출한 pixel 점:
(u0, v0), (u1, v1), (u2, v2), ...
```

`solvePnP()` 입력과 출력은 다음처럼 해석한다.

| 항목 | 내용 |
|------|------|
| 입력 3D 점 | 보정판 좌표계 기준 corner 좌표 |
| 입력 2D 점 | 이미지에서 검출한 corner pixel 좌표 |
| 입력 camera model | `fx`, `fy`, `cx`, `cy`, distortion |
| 출력 `rvec`, `tvec` | `T_camera_target`, 즉 target pose in camera |

## 보정 타깃 선택

Hand-eye용 타깃은 카메라가 pose를 안정적으로 추정할 수 있어야 한다.

| 타깃 | `T_camera_target` 추정 방식 | 권장도 | 비고 |
|------|-----------------------------|--------|------|
| 2D 체커보드 | corner 검출 + 실제 square size + `solvePnP()` | 높음 | 점이 많고 검출이 안정적이라 1차 선택 |
| 2D 원형 패턴 | 원 중심 검출 + 실제 중심 배치 + `solvePnP()` | 중간 | 중심점이 충분히 많고 배치가 정확해야 함 |
| 서로 다른 크기/색 원 3개 | 원 중심 3개만 사용 | 낮음 | pose ambiguity가 커서 hand-eye 입력으로 부족 |
| 3D 직육면체 블럭 | edge/corner 검출 또는 depth fitting | 낮음 | pose 추정이 흔들리기 쉬워 검증용에 가까움 |

실전에서는 체커보드가 가장 안전하다. 사용한 체커보드의 **inner corner 수**와
**square size meter 값**은 실제 출력물과 반드시 일치해야 한다.

## OpenCV hand-eye 입력 매핑

OpenCV `calibrateHandEye()`의 이름은 gripper/camera 기준으로 되어 있다. 이 프로젝트에서는
`gripper`를 실제 집게 TCP가 아니라 `tool0`로 해석한다.

| OpenCV 이름 | 프로젝트 transform | 의미 |
|-------------|--------------------|------|
| `R_gripper2base`, `t_gripper2base` | `T_base_tool0` | `tool0` pose in `base_link` |
| `R_target2cam`, `t_target2cam` | `T_camera_target` | target pose in camera |
| 출력 `R_cam2gripper`, `t_cam2gripper` | `T_tool0_camera` | camera pose in `tool0` |

중요한 점은 출력 이름이 `cam2gripper`여도, 여기서는 **`tool0 -> camera_color_optical_frame`로
그대로 publish**한다는 것이다. 역변환하지 않는다.

```mermaid
flowchart LR
  InputA["T_base_tool0<br/>R_gripper2base"] --> OpenCV["calibrateHandEye()"]
  InputB["T_camera_target<br/>R_target2cam"] --> OpenCV
  OpenCV --> Output["T_tool0_camera<br/>R_cam2gripper"]
  Output --> TF["/tf_static<br/>tool0 -> camera_color_optical_frame"]
```

## 전체 작업 흐름

```mermaid
flowchart TD
  Prep["단계 1<br/>보정판 고정<br/>카메라/UR driver 준비"] --> Capture["단계 2<br/>10-20개 샘플 캡처<br/>로봇 자세 다양화"]
  Capture --> Detect["단계 3<br/>각 이미지에서 체커보드 검출<br/>solvePnP로 T_camera_target 계산"]
  Detect --> Solve["단계 4<br/>calibrateHandEye로<br/>T_tool0_camera 계산"]
  Solve --> Save["단계 5<br/>hand_eye_calibration.yaml 저장"]
  Save --> Publish["단계 6<br/>/tf_static publish"]
  Publish --> Verify["단계 7<br/>reprojection error<br/>T_base_target 편차<br/>TF lookup 확인"]
```

## 현장 캡처 기준

좋은 샘플은 로봇 자세와 카메라 관측이 모두 다양하고 선명하다.

| 항목 | 좋은 샘플 | 나쁜 샘플 |
|------|-----------|-----------|
| 보드 위치 | 화면 안에 전체가 들어옴 | 일부가 잘림 |
| 보드 크기 | corner가 충분히 크게 보임 | 너무 멀어서 작게 보임 |
| 초점/노출 | corner 경계가 선명함 | blur, 반사, 그림자 |
| 로봇 자세 | wrist yaw/pitch/roll이 다양함 | 거의 같은 자세 반복 |
| 거리/방향 | 가까움/멀어짐, 좌/우/상/하 변화 | 한 위치 근처에서만 촬영 |
| 캡처 순간 | 로봇 정지 후 캡처 | 움직이는 중 캡처 |

권장 샘플 수는 최소 10개, 보통 15개 내외다. 샘플이 많아도 같은 자세만 반복하면 품질이
좋아지지 않는다.

## 실행 명령 요약

상세한 driver 실행과 freedrive 절차는
[샘플 캡처 가이드](../../docs/vision/SAMPLE_CAPTURE_GUIDE.md)를 기준으로 한다.
핵심 명령만 요약하면 다음과 같다.

샘플 캡처:

```bash
ros2 run object_detector capture_hand_eye_samples_interactive \
  --samples-file private/hand_eye/field_001/hand_eye_samples.yaml \
  --joint-states-topic /joint_states \
  --settle-sec 0.5 \
  --max-stale-sec 1.0 \
  --reject-on-checkerboard-failure
```

보정 풀기:

```bash
ros2 run object_detector solve_hand_eye_calibration \
  --samples-file private/hand_eye/field_001/hand_eye_samples.yaml \
  --output-file private/hand_eye/field_001/hand_eye_calibration.yaml \
  --resolved-samples-output private/hand_eye/field_001/resolved_hand_eye_samples.yaml
```

TF publish:

```bash
ros2 run object_detector publish_hand_eye_tf \
  --config-file private/hand_eye/field_001/hand_eye_calibration.yaml
```

검증:

```bash
ros2 run object_detector verify_hand_eye_tf \
  --config-file private/hand_eye/field_001/hand_eye_calibration.yaml \
  --lookup-base-camera \
  --check-pointcloud-transform
```

## 결과 YAML 해석

보정 결과 YAML은 다음 구조를 가진다.

```yaml
hand_eye_calibration:
  parent_frame: tool0
  child_frame: camera_color_optical_frame
  translation_m: [0.0, 0.0, 0.0]
  rotation_xyzw: [0.0, 0.0, 0.0, 1.0]
  status: measured
  solver:
    method: TSAI
    sample_count: 15
    samples_file: private/hand_eye/field_001/hand_eye_samples.yaml
  quality:
    target_translation_rms_m: 0.0
    target_rotation_rms_deg: 0.0
    reprojection_error_rms_px: 0.0
```

| 필드 | 의미 |
|------|------|
| `parent_frame` | TF parent. 기본값은 `tool0` |
| `child_frame` | TF child. 기본값은 `camera_color_optical_frame` |
| `translation_m` | `tool0` 기준 카메라 위치, meter |
| `rotation_xyzw` | `tool0` 기준 카메라 방향, quaternion `x, y, z, w` |
| `status` | 실측값이면 `measured` |
| `solver.sample_count` | solver에 사용한 샘플 수 |
| `quality.reprojection_error_*` | 체커보드 검출/pose 추정 품질 |
| `quality.target_*` | 샘플별 `T_base_target` 일관성 |

`status`가 `pending_measurement`, `placeholder`, `estimated`이면 실측값이 아니므로 실제
동작에 사용하면 안 된다.

## 품질 지표 읽는 법

| 지표 | 낮을수록 좋은 이유 | 커질 때 먼저 볼 것 |
|------|--------------------|--------------------|
| reprojection error | 체커보드 corner가 이미지에 잘 맞았다는 뜻 | blur, 반사, 잘린 보드, 잘못된 square size |
| target translation spread | 고정된 보드 위치가 샘플마다 비슷하다는 뜻 | 같은 자세 반복, joint/이미지 시간 불일치 |
| target rotation spread | 고정된 보드 방향이 샘플마다 비슷하다는 뜻 | wrist 회전 부족, 보드 검출 불안정 |
| outlier sample | 특정 샘플만 전체 일관성을 깨뜨림 | 해당 PNG와 debug overlay 확인 |

Solver가 outlier 후보를 출력하면 바로 삭제하기보다, 먼저 해당 이미지의 체커보드가 잘렸는지,
흐릿한지, 같은 자세를 반복한 것인지 확인한다.

## 자주 헷갈리는 지점

| 헷갈리는 지점 | 올바른 해석 |
|---------------|-------------|
| `cam2gripper` 출력은 뒤집어야 하나? | 아니다. 이 프로젝트에서는 그대로 `tool0 -> camera_color_optical_frame`로 publish한다. |
| `tool0` 대신 TCP를 써도 되나? | 기본 파이프라인은 `tool0` 기준이다. TCP offset이 필요한 로봇 명령과 혼동하지 않는다. |
| joint 값만 있으면 보정되나? | 아니다. 각 샘플마다 카메라가 본 `T_camera_target`가 필요하다. |
| 보정판을 손에 들고 움직여도 되나? | 이 절차에서는 안 된다. 보정판은 고정하고 로봇만 움직인다. |
| 샘플 수가 많으면 항상 좋은가? | 아니다. 다양하지 않은 샘플이나 나쁜 이미지가 많으면 오히려 품질이 떨어진다. |
| 단위는 mm인가? | YAML과 transform 계산은 meter 기준이다. |

`base_link`, `tool0`, `tool0_controller` 차이는
[좌표계 문서](../../docs/robot_control/03_좌표계.md)를 참고한다.

## 실패 원인 빠른 진단

```mermaid
flowchart TD
  Start["보정 결과가 이상함"] --> A{"체커보드 reprojection error가 큰가?"}
  A -- "예" --> B["이미지 확인<br/>blur, 반사, clipped board, inner corner 설정"]
  A -- "아니오" --> C{"T_base_target 편차가 큰가?"}
  C -- "예" --> D["샘플 다양성, joint/image 동기, 보드 고정 여부 확인"]
  C -- "아니오" --> E{"TF 방향이 이상한가?"}
  E -- "예" --> F["parent=tool0, child=camera_color_optical_frame<br/>역변환 publish 여부 확인"]
  E -- "아니오" --> G["pointcloud frame, base frame, detector config 확인"]
```

## 최종 체크리스트

캘리브레이션 결과를 사용하기 전에 아래 항목을 확인한다.

| 체크 | 기준 |
|------|------|
| 보정판 고정 | 캡처 중 보정판 위치와 방향이 바뀌지 않음 |
| 실제 `/joint_states` 사용 | fake/manual joint publish를 사용하지 않음 |
| 체커보드 설정 | inner corner 수와 square size가 실제 출력물과 일치 |
| 샘플 다양성 | wrist 회전, 거리, 화면 위치가 충분히 다양함 |
| YAML 상태 | `status: measured` |
| TF 방향 | `tool0 -> camera_color_optical_frame` |
| 검증 통과 | `verify_hand_eye_tf`가 YAML과 TF lookup을 통과 |
| pointcloud 변환 | 카메라 pointcloud를 `base_link` 기준으로 변환 가능 |
