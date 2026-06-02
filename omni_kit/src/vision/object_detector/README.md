# object_detector

Vision picking support package for wrist-mounted RealSense calibration.

## Hand-Eye Calibration

The solver estimates and writes `tool0 -> camera_color_optical_frame` directly.
Do not invert the OpenCV `calibrateHandEye()` result before saving.

Field calibration uses the lab UR5 controller IP `192.168.1.11`, matching
`omni_kit/config/network/*.yaml`. Before launching ROS drivers, confirm:

```bash
ping -c 3 192.168.1.11
```

The packaged scan pose defaults to the existing UR5 `PICK_READY` joint pose:

```yaml
joint_positions_rad: [0.0, -1.5707963267948966, 1.5707963267948966, -1.5707963267948966, -1.5707963267948966, 0.0]
```

Treat this as `requires_physical_validation`. Move the robot there at low speed
and confirm the actual wrist-mounted RealSense view, gripper clearance, and
checkerboard visibility before collecting calibration samples. Actual
calibration should happen after that physical pose check, preferably in the
same field session.

Expected sample data:

- `joint_positions_rad`: UR5 joints in `[shoulder_pan, shoulder_lift, elbow, wrist_1, wrist_2, wrist_3]` order, or a joint-name mapping.
- `target_observation`: camera-side target pose source.
  - `type: checkerboard` with an image and camera intrinsics. The project default board is 15 x 7 inner corners with 0.0155 m squares; add YAML geometry only when using another board.
  - `type: circle_board` / `circle_centers` with at least 4 known object/image center pairs.
  - Direct cached `T_camera_target` transform for repeated runs.
- Optional cached `T_base_tool0` transform when calibrated FK from MoveIt/controller is preferred over nominal UR5 DH FK.

Checkerboard geometry resolution order is project default, then samples YAML, then solver CLI override.
Override the default board from YAML:

```yaml
checkerboard:
  inner_corners: [15, 7]
  square_size_m: 0.0155
```

Capture one field sample after the robot has been moved to a confirmed scan or
calibration pose and the checkerboard is visible:

```bash
ros2 run object_detector capture_hand_eye_sample \
  --samples-file /path/to/hand_eye_samples.yaml \
  --sample-id sample_01
```

Repeat for 10-20 diverse wrist poses while the calibration board stays fixed.
The command records `/joint_states`, `/camera/color/image_raw`, and
`/camera/color/camera_info`, writes a PNG image beside the samples YAML, and
keeps the YAML compatible with `solve_hand_eye_calibration`.

For field sessions, use the interactive freedrive capture loop. The tool only
subscribes to ROS topics; it does not open an RTDE receive connection and does
not enable or disable freedrive:

```bash
ros2 run object_detector capture_hand_eye_samples_interactive \
  --samples-file private/hand_eye/field_001/hand_eye_samples.yaml \
  --joint-states-topic /joint_states \
  --settle-sec 0.5 \
  --max-stale-sec 1.0 \
  --reject-on-checkerboard-failure
```

Press `Enter` or `c` after the robot is stopped to save a sample, and `q` to
quit. The default checkerboard check uses 15 x 7 inner corners with 0.0155 m
squares. See `refs/user/HAND_EYE_SAMPLE_CAPTURE_GUIDE.md` for the field
checklist and bad-sample examples.

`/joint_states` must come from the real UR driver `joint_state_broadcaster`.
Do not manually publish fake `sensor_msgs/JointState` during hand-eye capture.
Bring up the UR driver and verify the live state before collecting samples:

```bash
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 \
  robot_ip:=192.168.1.11 \
  launch_rviz:=false \
  initial_joint_controller:=passthrough_trajectory_controller
```

After pressing PolyScope `Play`, confirm the topics and TF chain:

```bash
ros2 topic echo /io_and_status_controller/robot_program_running --once
ros2 control list_controllers
ros2 topic hz /joint_states
ros2 topic echo /joint_states --once
ros2 run tf2_ros tf2_echo base_link tool0
```

Use `/ur5_command` only for a separate motion smoke test when
`ur5_waypoint_controller` is intentionally running with `command_source:=topic`.
The safe smoke command is:

```bash
ros2 topic pub --once /ur5_command std_msgs/msg/String "{data: 'z'}"
```

Do not issue pick/place commands such as `15` while collecting calibration
samples; create capture poses with freedrive.

Solve:

```bash
ros2 run object_detector solve_hand_eye_calibration \
  --samples-file /path/to/hand_eye_samples.yaml \
  --output-file /path/to/hand_eye_calibration.yaml \
  --resolved-samples-output /path/to/resolved_hand_eye_samples.yaml
```

For a one-off board, override YAML/default values from the CLI:

```bash
ros2 run object_detector solve_hand_eye_calibration \
  --samples-file /path/to/hand_eye_samples.yaml \
  --output-file /path/to/hand_eye_calibration.yaml \
  --checkerboard-inner-corners 11 8 \
  --checkerboard-square-size-m 0.02
```

Publish measured static TF:

```bash
ros2 run object_detector publish_hand_eye_tf \
  --config-file /path/to/hand_eye_calibration.yaml
```

Validate YAML and, when UR5 TF is running, verify the full chain:

```bash
ros2 run object_detector verify_hand_eye_tf \
  --config-file /path/to/hand_eye_calibration.yaml \
  --lookup-base-camera \
  --base-frame base_link
```

When pointcloud streaming is active, verify that `/camera/depth/color/points`
can be transformed into `base_link`:

```bash
ros2 run object_detector verify_hand_eye_tf \
  --config-file /path/to/hand_eye_calibration.yaml \
  --lookup-base-camera \
  --check-pointcloud-transform
```

The packaged `config/hand_eye_calibration.yaml` is intentionally marked
`pending_measurement`; normal publishing requires solver output with
`status: measured`.

This hand-eye task stops at scan pose configuration, sample capture, solver
output, static TF, and pointcloud transform smoke checks. ROI filtering, table
removal, PCA yaw, `/vision/pick_pose`, and waypoint-controller vision commands
belong to the following RGB-D detection and UR5 integration tasks.

## RGB-D Box Detector

The detector consumes `/camera/depth/color/points`, transforms the cloud into
`base_link`, filters the configured ROI above `table_height_m`, clusters the
remaining points, and publishes labeled candidates on `/vision/pick_poses`.
Only the selected candidate is published as a `PoseStamped` on `/vision/pick_pose`.
While the temporal filter warms up, the detector keeps `/vision/pick_pose`
fresh with the raw selected pose; once a stable filtered pose is available, it
publishes that filtered pose instead.
Debug geometry is published on `/vision/pick_debug_markers`. When
`image_assist.enabled` is true, the detector
also subscribes to `/camera/color/image_raw` and `/camera/color/camera_info` to
use configurable HSV masks for candidate scoring, point/image yaw fusion, and
optional `solvePnPRansac` refinement of candidate x/y center and yaw.

Run the detector after RealSense bridge, UR5 TF, and measured hand-eye static
TF are active. The launch file defaults to the Python detector backend:

```bash
ros2 launch object_detector rgbd_box_detector.launch.py
```

To run the PCL detector backend explicitly:

```bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  detector_backend:=pcl
```

For camera-edge debugging, enable the OpenCV monitor grid. The grid is drawn
only on the monitor image and is computed from the incoming image size, so the
current 848x480 stream and future resolution changes use the same options. Each
cell is labeled with a zero-based `col,row` coordinate:

```bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  monitor_debug_grid:=true \
  monitor_debug_grid_cols:=8 \
  monitor_debug_grid_rows:=6 \
  monitor_debug_grid_labels:=true
```

The OpenCV monitor labels candidates as `block_1`, `block_2`, and so on. Labels
are stable for one detector process: each number follows the same physical
block by 3D center within `detector.selection.max_tracking_distance_m`, and a
number is not reused for a different new block until the detector restarts. Left
click a labeled box to select it; right click or press `c` to clear selection.
The same selection path is available from ROS2:

```bash
ros2 service call /vision/select_pick_pose \
  voice_robot_interfaces/srv/SelectVisionPickPose "{label: 'block_1'}"
```

After a candidate is selected, `/vision/pick_pose` keeps that exact label
selected. If the selected block is lost longer than
`detector.selection.lost_timeout_sec`, selection is cleared and
`/vision/pick_pose` stops updating.

Tune ROI, table clearance, clustering, expected box prior, partial visibility,
pick z, selection, and gripper yaw offset in `config/vision_picking.yaml`. The
selected published pose uses the detected box x/y center, z as top surface minus
`detector.pick_z.top_offset_m`, and a top-down tool orientation whose yaw is
aligned to the PCA short axis. Debug markers keep the box center and dimensions
for visualization. The default config keeps `expected_box.partial_visibility`
disabled so the Python backend uses image assist with the full expected-box
prior. Enable partial visibility only when explicitly testing sparse PCL
detections near the camera edge.
The default detector config keeps `detector.pick_z.use_expected_box_top`
false and snaps observed top height to the only supported placements:
table support at 0mm or jig support at 16mm. With the default 20mm block and
10mm pick offset, `/vision/pick_pose` z is about 10mm on the table and 26mm on
the jig; observations between those support heights are rejected instead of
publishing an unstable intermediate z.
When support snapping is enabled, x/y/yaw PCA also uses only the selected
support band: table support keeps points above 10mm up to the 20mm block top,
and jig support keeps points above 26mm up to the 36mm block top, with the
configured snap tolerance as upper noise allowance. This prevents 16mm jig
points from pulling the block center or yaw.
`image_assist` keeps the 3D pose grounded in valid depth/pointcloud data. Image
contours can improve candidate scoring and yaw stability, but image-only
contours do not publish pick poses. When `image_assist.pnp_correction.enabled`
is true and an `expected_box` prior is available, the matched contour rectangle
is paired with the known 60x40mm top rectangle and OpenCV `solvePnPRansac`
replaces each candidate's x/y center and yaw. The z value and pick height still
come from depth/support snapping. The default HSV mask targets the current black
block and can be extended with additional mask entries for future block colors.
For field tuning without publishing `/vision/pick_pose`, run the metrics node:

```bash
ros2 run object_detector rgbd_box_metrics --ros-args \
  -p config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml \
  -p duration_sec:=10.0
```

It reports raw/stable detection rate, rejection reasons, image assist states,
point/cluster counts, center spread, yaw confidence, and long-axis yaw spread
for the configured detector.
