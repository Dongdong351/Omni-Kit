#!/usr/bin/env python3
"""8 슬롯 (pick 4 + place 4) Pick&Place 노드.

흐름:
  HOME → PICK_READY → [입력 대기]
    │  명령: pick_i, place_j (두 자리 숫자)
    ▼
  PICK_READY → pick_i_above   (joint motion, move_single)
    → pick_i               (carteisan descent)
    → gripper close
    → pick_i_above         (cartesian ascent)
    → place_j_above        (joint motion)
    → place_j              (cartesian descent)
    → gripper open
    → place_j_above        (cartesian ascent)
    → PICK_READY           (joint motion)
  반복.

의존:
  - ur_robot_driver (passthrough_trajectory_controller)
  - ur_moveit_config (MoveGroup, /compute_fk, /compute_cartesian_path)
  - onrobot_driver (그리퍼)
"""

import math
import time

import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient

from control_msgs.action import FollowJointTrajectory
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from builtin_interfaces.msg import Duration as DurationMsg
from geometry_msgs.msg import Pose
from onrobot_msgs.msg import FGCommand

from ament_index_python.packages import get_package_share_directory

from ur5_waypoint_controller.command_source import (
    KeyboardCommandSource, RosTopicCommandSource,
    SlotCommand, TestZOffsetCommand, MoveToSlotCommand,
)
from ur5_waypoint_controller.slot_loader import (
    JOINT_NAMES, load_slots, Slot, SlotConfig,
)
from ur5_waypoint_controller.cartesian_motion import (
    CartesianMotionClient, pose_with_z_offset, pose_distance,
)


def _deg(*degrees):
    return [math.radians(d) for d in degrees]


HOME       = _deg(0.00, -90.00,   0.00, -90.00,   0.00, 0.00)
PICK_READY = _deg(0.00, -90.00,  90.00, -90.00, -90.00, 0.00)


# ── 모션 파라미터 ────────────────────────────────────────────────────────
MAX_JOINT_VELOCITY   = math.radians(45.0)
INITIAL_MAX_VELOCITY = math.radians(25.0)
MIN_SEGMENT_TIME     = 2.0


def compute_segment_time(start, end, max_velocity, min_time=MIN_SEGMENT_TIME):
    return max(min_time, max(abs(e - s) for s, e in zip(start, end)) / max_velocity)


class SlotRunner(Node):
    def __init__(self):
        super().__init__("slot_runner")

        self.declare_parameter(
            "action_server",
            "/passthrough_trajectory_controller/follow_joint_trajectory",
        )
        self.declare_parameter(
            "slots_yaml",
            str(_default_slots_path()),
        )
        self.declare_parameter("gripper_open_diameter",  38.5)
        self.declare_parameter("gripper_close_diameter", 28.2)
        self.declare_parameter("gripper_force",          20.0)
        self.declare_parameter("gripper_wait",            2.0)
        # 명령 소스 — "keyboard" (단말 raw key) 또는 "topic" (/ur5_command 구독)
        self.declare_parameter("command_source",          "keyboard")
        self.declare_parameter("command_topic",           "/ur5_command")

        self.declare_parameter("cartesian_step_m",        0.005)   # 5 mm 보간
        self.declare_parameter("cartesian_jump_thresh",   5.0)     # IK 분기 점프 제한
        # 두 가지 cartesian 속도:
        #   transit  = 큰 이동 (pick_ready↔above, above↔above)
        #   approach = 픽/플레이스 직전 하강·상승 (안전 위해 천천히)
        self.declare_parameter("transit_velocity_m_s",    0.20)    # 200 mm/s
        self.declare_parameter("approach_velocity_m_s",   0.05)    #  50 mm/s
        self.declare_parameter("cartesian_min_seg_sec",   1.0)     # segment 최소 시간 (가속/감속 시각적으로 보이도록)

        action_server = self.get_parameter("action_server").get_parameter_value().string_value
        self._slots_yaml = self.get_parameter("slots_yaml").get_parameter_value().string_value
        self._gripper_open_d  = self.get_parameter("gripper_open_diameter").get_parameter_value().double_value
        self._gripper_close_d = self.get_parameter("gripper_close_diameter").get_parameter_value().double_value
        self._gripper_force   = self.get_parameter("gripper_force").get_parameter_value().double_value
        self._gripper_wait    = self.get_parameter("gripper_wait").get_parameter_value().double_value
        self._step_m          = self.get_parameter("cartesian_step_m").get_parameter_value().double_value
        self._jump_thresh     = self.get_parameter("cartesian_jump_thresh").get_parameter_value().double_value
        self._transit_v       = self.get_parameter("transit_velocity_m_s").get_parameter_value().double_value
        self._approach_v      = self.get_parameter("approach_velocity_m_s").get_parameter_value().double_value
        self._cart_min_sec    = self.get_parameter("cartesian_min_seg_sec").get_parameter_value().double_value

        # 슬롯 로드
        self.get_logger().info(f"Loading slots: {self._slots_yaml}")
        self._slots: SlotConfig = load_slots(self._slots_yaml)
        self.get_logger().info(
            f"  pick={list(self._slots.pick_slots.keys())}, "
            f"place={list(self._slots.place_slots.keys())}, "
            f"approach_offset={self._slots.approach_offset_m*1000:.0f}mm"
        )

        # Action client
        self._client = ActionClient(self, FollowJointTrajectory, action_server)
        self._action_server_name = action_server
        self.get_logger().info(f"Waiting for action server: {action_server}")
        self._wait_for_action_server()
        self.get_logger().info("Action server connected.")

        # MoveIt2 카르테시안 클라이언트
        self._cart = CartesianMotionClient(self, JOINT_NAMES)
        if not self._cart.wait_for_services(timeout_sec=15.0):
            raise RuntimeError("MoveIt2 services 미연결 — ur_moveit.launch.py 실행 확인")

        # 그리퍼
        self._gripper_pub = self.create_publisher(FGCommand, "/fg_command", 10)
        self.get_logger().info("Gripper publisher ready.")

        self._last_position = None

    # ── trajectory 송출 ────────────────────────────────────────────────
    @staticmethod
    def _to_duration(t: float) -> DurationMsg:
        return DurationMsg(sec=int(t), nanosec=int((t % 1) * 1e9))

    def move_single(self, target, label="", duration=None, max_velocity=None) -> bool:
        """단일 joint config로 이동 (joint cubic 보간)."""
        if duration is None:
            if self._last_position is None or max_velocity is None:
                self.get_logger().error(f"[{label}] duration/max_velocity 모두 None")
                return False
            duration = compute_segment_time(self._last_position, target, max_velocity)

        goal = FollowJointTrajectory.Goal()
        goal.trajectory.joint_names = JOINT_NAMES

        pt = JointTrajectoryPoint()
        pt.positions = list(target)
        pt.velocities = [0.0] * len(JOINT_NAMES)
        pt.time_from_start = self._to_duration(duration)
        goal.trajectory.points.append(pt)

        self.get_logger().info(f"[{label}] move_single ({duration:.2f}s)")
        return self._send(goal, label) and self._update_last(target)

    def move_cartesian(self, target_pose: Pose, label="", velocity: float = None) -> bool:
        """현재 위치 → target_pose 카르테시안 직선.

        compute_cartesian_path는 직선 가능 여부 검증과 끝 joint(IK 결과) 추출에만 사용하고,
        실제 송출은 시작/끝 두 point만 가진 단일 segment trajectory로 압축한다.
        그러면 controller가 자체 cubic 보간으로 부드러운 가속/감속을 처리 (move_single 패턴).
        TCP는 joint cubic이라 약간 곡선이지만 짧은 거리(예: 30mm)에선 곡률 미미.

        velocity (m/s): 카르테시안 속도. None이면 transit_velocity_m_s 사용.
        """
        if self._last_position is None:
            self.get_logger().error(f"[{label}] last_position 없음")
            return False

        v = self._transit_v if velocity is None else velocity

        start_pose = self._cart.get_fk(self._last_position)
        if start_pose is None:
            return False

        traj, fraction = self._cart.compute_path(
            start_joint=self._last_position,
            waypoints=[start_pose, target_pose],
            max_step=self._step_m,
            jump_threshold=self._jump_thresh,
            avoid_collisions=False,
        )
        if traj is None or fraction < 0.99:
            self.get_logger().error(
                f"[{label}] cartesian 풀이 실패 (fraction={fraction:.2f})"
            )
            return False

        # 끝 joint config(IK 결과) 추출 — 직선 보장된 자세
        end_joint = list(traj.joint_trajectory.points[-1].positions)

        distance_m = pose_distance(start_pose, target_pose)
        duration = max(self._cart_min_sec, distance_m / v)

        self.get_logger().info(
            f"[{label}] move_cartesian (single segment, "
            f"dist={distance_m*1000:.0f}mm, v={v:.2f}m/s, t={duration:.2f}s, frac={fraction:.2f})"
        )
        # move_single 패턴으로 송출 — controller가 cubic 보간
        return self.move_single(end_joint, label, duration=duration)

    def _wait_for_action_server(self, log_period_sec: float = 5.0):
        """액션 서버가 advertise될 때까지 무한 대기. 5초마다 한 번씩 로그.
        ros2 launch로 묶여 있어 ctrl-c는 launch 레벨에서 처리."""
        elapsed = 0.0
        while rclpy.ok():
            if self._client.wait_for_server(timeout_sec=1.0):
                return
            elapsed += 1.0
            if elapsed % log_period_sec < 1.0:
                self.get_logger().warn(
                    f"action server '{self._action_server_name}' 대기 중 "
                    f"— External Control 실행 확인 ({elapsed:.0f}s)"
                )

    def _send(self, goal, tag) -> bool:
        """goal 송출. 연결 문제(서버 없음/rejected/INVALID_GOAL)는 무한 재시도,
        실제 모션 에러(PATH/GOAL tolerance violated 등)는 False 반환 → 노드 종료."""
        attempt = 0
        while rclpy.ok():
            attempt += 1
            if not self._client.server_is_ready():
                self.get_logger().warn(
                    f"[{tag}] action server 끊김 — External Control 재시작 대기"
                )
                self._wait_for_action_server()

            send_future = self._client.send_goal_async(goal)
            rclpy.spin_until_future_complete(self, send_future)
            gh = send_future.result()
            if gh is None or not gh.accepted:
                self.get_logger().warn(
                    f"[{tag}] Goal rejected (attempt {attempt}) "
                    f"— External Control 미실행 의심, 재시도 대기"
                )
                time.sleep(1.0)
                continue

            result_future = gh.get_result_async()
            rclpy.spin_until_future_complete(self, result_future)
            wrapped = result_future.result()
            if wrapped is None:
                self.get_logger().warn(f"[{tag}] result 없음 — 재시도")
                time.sleep(1.0)
                continue
            result = wrapped.result
            if result.error_code == FollowJointTrajectory.Result.SUCCESSFUL:
                return True
            if result.error_code == FollowJointTrajectory.Result.INVALID_GOAL:
                self.get_logger().warn(
                    f"[{tag}] INVALID_GOAL ({result.error_string}) "
                    f"— controller 미준비 의심, 재시도"
                )
                time.sleep(1.0)
                continue
            # PATH_TOLERANCE_VIOLATED / GOAL_TOLERANCE_VIOLATED 등 실제 모션 에러
            self.get_logger().error(
                f"[{tag}] Failed: error_code={result.error_code}, {result.error_string}"
            )
            return False
        return False

    def _update_last(self, pos) -> bool:
        self._last_position = list(pos)
        return True

    # ── 그리퍼 ────────────────────────────────────────────────────────
    def _gripper_send(self, diameter: float, label: str):
        msg = FGCommand()
        msg.command = 1
        msg.target_diameter = diameter
        msg.target_force = self._gripper_force
        msg.grip_type = 0
        self._gripper_pub.publish(msg)
        self.get_logger().info(f"Gripper {label} → {diameter}mm (wait {self._gripper_wait}s)")
        time.sleep(self._gripper_wait)

    def gripper_open(self):
        self._gripper_send(self._gripper_open_d, "open")

    def gripper_close(self):
        self._gripper_send(self._gripper_close_d, "close")

    # ── Z+ offset 테스트 ─────────────────────────────────────────────
    def test_z_offset(self) -> bool:
        """현재 위치(=last_position)에서 base frame z+ offset 만큼 cartesian 이동 후 복귀.
        base frame z+가 실제로 위 방향인지 확인하는 안전 체크.
        안전을 위해 approach 속도(느린 쪽) 사용."""
        if self._last_position is None:
            self.get_logger().error("[z_test] last_position 없음")
            return False

        current_pose = self._cart.get_fk(self._last_position)
        if current_pose is None:
            self.get_logger().error("[z_test] 현재 pose FK 실패")
            return False

        offset = self._slots.approach_offset_m
        above_pose = pose_with_z_offset(current_pose, offset)

        self.get_logger().info(
            f"[z_test] z+{offset*1000:.0f}mm 방향 이동 시작 "
            f"(현재 z={current_pose.position.z:.3f}m → 목표 z={above_pose.position.z:.3f}m)"
        )
        if not self.move_cartesian(above_pose, "z_test +z", velocity=self._approach_v):
            return False

        self.get_logger().info("[z_test] 1초 정지 후 복귀")
        time.sleep(1.0)

        if not self.move_cartesian(current_pose, "z_test return", velocity=self._approach_v):
            return False

        self.get_logger().info("[z_test] 완료. base frame z+ 방향이 위쪽이 맞음.")
        return True

    # ── 슬롯 자세 근접 검사 / 안전 ascent ────────────────────────────
    def _is_at_slot(self, joint_config, tol_rad: float = math.radians(2.0)) -> bool:
        """현재 joint가 어느 슬롯의 측정 자세와 tol_rad 이내로 가까우면 True.
        m 명령 후나 직전 픽 시 cartesian descent로 슬롯에 머물러 있는 경우를 감지."""
        if joint_config is None:
            return False
        for slot in self._slots.all_slots().values():
            if all(abs(a - b) < tol_rad for a, b in zip(joint_config, slot.joint)):
                return True
        return False

    def _ascent_if_at_slot(self) -> bool:
        """현재 위치가 슬롯 자세에 가까우면 그 위치의 above로 cartesian ascent.
        다음에 큰 joint motion을 안전하게 시작하기 위함. 이미 안전한 자세이면 그대로 True."""
        if not self._is_at_slot(self._last_position):
            return True
        current_pose = self._cart.get_fk(self._last_position)
        if current_pose is None:
            self.get_logger().error("[ascent] 현재 pose FK 실패")
            return False
        above_pose = pose_with_z_offset(current_pose, self._slots.approach_offset_m)
        self.get_logger().info("[ascent] 슬롯 자세 — 큰 이동 전 above로 ascent")
        return self.move_cartesian(above_pose, "ascent", velocity=self._approach_v)

    # ── 슬롯으로 안전 이동 (측정·조정용) ──────────────────────────────
    def move_to_slot(self, slot: Slot) -> bool:
        """슬롯의 측정 자세로 안전하게 이동 후 정지.

        흐름:
          1) 현재 위치가 슬롯 자세이면 그 슬롯의 above로 ascent (충돌 회피)
          2) target 슬롯의 above로 joint motion (IK + 큰 이동)
          3) target 슬롯으로 cartesian descent (직선 하강)

        그리퍼 상태는 유지 (사용자가 free drive로 조정·재측정할 수 있도록)."""
        z_off = self._slots.approach_offset_m

        # 1) 현재 슬롯에서 출발하면 above로 ascent
        if not self._ascent_if_at_slot():
            return False

        # 2) target above로 joint motion
        target_pose = self._cart.get_fk(slot.joint)
        if target_pose is None:
            self.get_logger().error(f"[move→{slot.name}] FK 실패")
            return False
        above_pose = pose_with_z_offset(target_pose, z_off)
        if not self.move_pose_via_joint(above_pose, seed_joint=slot.joint,
                                        label=f"→{slot.name}_above"):
            return False

        # 3) cartesian descent로 슬롯 자세 도달
        return self.move_cartesian(target_pose, f"↓{slot.name}",
                                   velocity=self._approach_v)

    # ── pose → joint motion (큰 이동) ─────────────────────────────────
    def move_pose_via_joint(self, target_pose: Pose, seed_joint, label: str,
                            max_velocity=MAX_JOINT_VELOCITY) -> bool:
        """target_pose의 IK를 seed_joint 근처에서 풀어 joint trajectory로 이동.
        큰 이동은 카르테시안 직선보다 joint 공간에서 부드럽고 빠르며 모터 부담이 적다."""
        target_joint = self._cart.get_ik(target_pose, seed_joint=seed_joint)
        if target_joint is None:
            self.get_logger().error(f"[{label}] IK 실패 — fallback to cartesian")
            return self.move_cartesian(target_pose, label)
        return self.move_single(target_joint, label, max_velocity=max_velocity)

    # ── 슬롯 시퀀스 ──────────────────────────────────────────────────
    def run_pick_place(self, source: Slot, target: Slot) -> bool:
        """source 슬롯에서 잡아 target 슬롯에 놓는다.
        하강·상승은 cartesian 직선(approach 속도), 슬롯 사이 큰 이동은 joint motion."""
        z_off = self._slots.approach_offset_m

        src_pose    = self._cart.get_fk(source.joint)
        tgt_pose    = self._cart.get_fk(target.joint)
        if src_pose is None or tgt_pose is None:
            self.get_logger().error("FK 실패")
            return False
        src_above   = pose_with_z_offset(src_pose, z_off)
        tgt_above   = pose_with_z_offset(tgt_pose, z_off)

        # 0. 시작점이 슬롯 자세이면(예: m 명령 후) 먼저 ascent
        if not self._ascent_if_at_slot():
            return False

        # 1. 현재 위치 → src_above (큰 이동, joint motion)
        if not self.move_pose_via_joint(src_above, seed_joint=source.joint,
                                        label=f"→{source.name}_above"):
            return False

        # 2. src_above → src (cartesian descent, approach 속도)
        if not self.move_cartesian(src_pose, f"↓{source.name}", velocity=self._approach_v):
            return False
        self.gripper_close()

        # 3. src → src_above (cartesian ascent, approach 속도)
        if not self.move_cartesian(src_above, f"↑{source.name}_above", velocity=self._approach_v):
            return False

        # 4. src_above → tgt_above (큰 이동, joint motion)
        if not self.move_pose_via_joint(tgt_above, seed_joint=target.joint,
                                        label=f"→{target.name}_above"):
            return False

        # 5. tgt_above → tgt (cartesian descent, approach 속도)
        if not self.move_cartesian(tgt_pose, f"↓{target.name}", velocity=self._approach_v):
            return False
        self.gripper_open()

        # 6. tgt → tgt_above (cartesian ascent, approach 속도)
        if not self.move_cartesian(tgt_above, f"↑{target.name}_above", velocity=self._approach_v):
            return False

        # 7. tgt_above → PICK_READY (joint motion)
        return self.move_single(PICK_READY, "Pick Ready", max_velocity=INITIAL_MAX_VELOCITY)


def _default_slots_path():
    from pathlib import Path
    share = Path(get_package_share_directory("ur5_waypoint_controller"))
    return share / "config" / "slots.yaml"


def main():
    rclpy.init()
    node = SlotRunner()

    # 명령 소스 선택
    src_kind = node.get_parameter("command_source").get_parameter_value().string_value
    if src_kind == "topic":
        topic = node.get_parameter("command_topic").get_parameter_value().string_value
        cmd = RosTopicCommandSource(node, topic=topic)
        node.get_logger().info(f"Command source: ROS topic {topic}")
    elif src_kind == "keyboard":
        cmd = KeyboardCommandSource()
        node.get_logger().info("Command source: keyboard (raw mode)")
    else:
        node.get_logger().error(
            f"Unknown command_source: {src_kind!r}. 'keyboard' 또는 'topic' 사용."
        )
        rclpy.shutdown()
        return

    try:
        node.get_logger().info("=== Home ===")
        if not node.move_single(HOME, "Home", duration=8.0):
            return

        node.get_logger().info("=== Pick Ready ===")
        if not node.move_single(PICK_READY, "Pick Ready",
                                max_velocity=INITIAL_MAX_VELOCITY):
            return

        # 초기 그리퍼 open (Pick Ready 도착 후)
        node.gripper_open()

        while rclpy.ok():
            cmd_received = cmd.wait_for_command(node.get_logger())
            if cmd_received is None:
                break

            if isinstance(cmd_received, TestZOffsetCommand):
                node.get_logger().info("=== Z+ offset 테스트 ===")
                if not node.test_z_offset():
                    node.get_logger().error("Z 테스트 중단.")
                    return
                continue

            if isinstance(cmd_received, MoveToSlotCommand):
                try:
                    slot = node._slots.get(cmd_received.slot)
                except KeyError as e:
                    node.get_logger().error(f"슬롯 미정의: {e}")
                    continue
                node.get_logger().info(f"=== Move to {cmd_received.slot} ===")
                if not node.move_to_slot(slot):
                    node.get_logger().error("이동 실패.")
                    return
                # 그리퍼는 그대로 (측정·조정 중)
                continue

            if isinstance(cmd_received, SlotCommand):
                try:
                    src = node._slots.get(cmd_received.source)
                    tgt = node._slots.get(cmd_received.target)
                except KeyError as e:
                    node.get_logger().error(f"슬롯 미정의: {e}")
                    continue

                node.get_logger().info(f"=== {cmd_received.source} → {cmd_received.target} ===")
                if not node.run_pick_place(src, tgt):
                    node.get_logger().error("Sequence aborted.")
                    return
                # 픽플레이스 끝, 다음 픽 위해 다시 open
                node.gripper_open()
                continue

            node.get_logger().warn(f"알 수 없는 명령: {cmd_received!r}")

    except KeyboardInterrupt:
        node.get_logger().info("Interrupted by user.")
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
