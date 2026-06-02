"""reference_frame ("base" | "tool") + 입력(mm/deg)을 MoveIt이 이해하는
geometry_msgs/Pose (m + quaternion, base_frame 기준)로 변환.

- base: 입력 좌표 = TCP target. tool0 target으로 변환 후 MoveIt에 전달.
- tool: 입력 = 현재 TCP 기준 상대 변위. TF lookup으로 합성 후 마찬가지로 tool0 target으로 변환.

TCP offset (tool0 → TCP) 처리:
  사용자/펜던트와 동일하게 TCP 위치를 명령 기준으로 쓰도록, 사용자 입력은 항상 TCP target으로
  해석. MoveIt의 planning_link는 여전히 tool0이므로 마지막에 tool0 target으로 한 번 변환.
  변환 공식: tool0_pos = tcp_pos − R(tcp_quat) · tcp_offset_vec, tool0_quat = tcp_quat.
  tcp_offset_xyz_m=(0,0,0)이면 변환이 noop (이전 동작과 동등).
"""

from typing import Optional, Tuple

import rclpy
from geometry_msgs.msg import Pose, PoseStamped, Vector3
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from tf2_geometry_msgs import do_transform_pose
from tf2_ros import Buffer, ConnectivityException, ExtrapolationException, LookupException, TransformListener

from .units import deg_to_rad, mm_to_m, rpy_to_quat


def _to_pose(position_mm: Vector3, rpy_deg: Vector3) -> Pose:
    p = Pose()
    p.position.x = mm_to_m(position_mm.x)
    p.position.y = mm_to_m(position_mm.y)
    p.position.z = mm_to_m(position_mm.z)
    qx, qy, qz, qw = rpy_to_quat(
        deg_to_rad(rpy_deg.x), deg_to_rad(rpy_deg.y), deg_to_rad(rpy_deg.z)
    )
    p.orientation.x = qx
    p.orientation.y = qy
    p.orientation.z = qz
    p.orientation.w = qw
    return p


def _quat_mul(
    a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]
) -> Tuple[float, float, float, float]:
    """Hamilton product: a ⊗ b. (x, y, z, w) 순서."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def _quat_rotate(
    q: Tuple[float, float, float, float], v: Tuple[float, float, float]
) -> Tuple[float, float, float]:
    """v를 q로 회전 (q v q*)."""
    vx, vy, vz = v
    p = (vx, vy, vz, 0.0)
    qx, qy, qz, qw = q
    qc = (-qx, -qy, -qz, qw)
    rx, ry, rz, _ = _quat_mul(_quat_mul(q, p), qc)
    return (rx, ry, rz)


class FrameResolver:
    """base/tool frame을 MoveIt 절대 pose로 변환."""

    def __init__(
        self,
        node: Node,
        base_frame: str,
        tcp_frame: str,
        tcp_offset_xyz_m: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        tf_lookup_timeout_sec: float = 1.0,
    ) -> None:
        self._node = node
        self._base = base_frame
        self._tcp = tcp_frame
        self._tcp_offset = (
            float(tcp_offset_xyz_m[0]),
            float(tcp_offset_xyz_m[1]),
            float(tcp_offset_xyz_m[2]),
        )
        self._tf_timeout = Duration(seconds=tf_lookup_timeout_sec)
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, node)

    def resolve(
        self, reference_frame: str, position_mm: Vector3, rpy_deg: Vector3
    ) -> Tuple[Optional[Pose], str]:
        if reference_frame == "base":
            return self._resolve_base(position_mm, rpy_deg)
        # self._base (보통 "base_link")는 별칭. yaml의 reference_frame이
        # "base_link"로 저장된 케이스 (waypoint capture 시 base→base_link 변환
        # 후 저장된 좌표)는 추가 변환 없이 tool0 offset만 적용.
        if reference_frame in ("base_link", self._base):
            return self._resolve_base_link(position_mm, rpy_deg)
        if reference_frame == "tool":
            return self._resolve_tool(position_mm, rpy_deg)
        return None, f"unsupported reference_frame: {reference_frame!r}"

    def base_pose_to_tool0(self, tcp_pose: Pose) -> Pose:
        """self._base 기준 TCP target Pose → 같은 frame의 tool0 target Pose.

        ProgramRunner가 waypoint를 직접 Pose로 갖고 있을 때 _resolve_base를
        거치지 않고 변환만 하기 위함 (Vector3 round-trip 회피).
        """
        tcp_pos = (tcp_pose.position.x, tcp_pose.position.y, tcp_pose.position.z)
        tcp_quat = (
            tcp_pose.orientation.x, tcp_pose.orientation.y,
            tcp_pose.orientation.z, tcp_pose.orientation.w,
        )
        tool0_pos, tool0_quat = self._tcp_to_tool0(tcp_pos, tcp_quat)
        out = Pose()
        out.position.x, out.position.y, out.position.z = tool0_pos
        out.orientation.x, out.orientation.y, out.orientation.z, out.orientation.w = tool0_quat
        return out

    def tool0_pose_to_tcp(self, tool0_pose: Pose) -> Pose:
        """self._base 기준 tool0 Pose → 같은 frame의 TCP Pose.

        compute_fk가 반환하는 tool0 pose에 TCP offset을 더해 실제 작업점(TCP)
        위치로 변환. base_pose_to_tool0의 역변환.
        """
        tool0_pos = (tool0_pose.position.x, tool0_pose.position.y, tool0_pose.position.z)
        tool0_quat = (
            tool0_pose.orientation.x, tool0_pose.orientation.y,
            tool0_pose.orientation.z, tool0_pose.orientation.w,
        )
        tcp_pos, tcp_quat = self._tool0_to_tcp(tool0_pos, tool0_quat)
        out = Pose()
        out.position.x, out.position.y, out.position.z = tcp_pos
        out.orientation.x, out.orientation.y, out.orientation.z, out.orientation.w = tcp_quat
        return out

    def transform_to_base_frame(
        self, pose_stamped: PoseStamped
    ) -> Tuple[Optional[Pose], str]:
        """입력 PoseStamped를 self._base (보통 base_link)로 변환해 반환.

        주 사용처: /tcp_pose_broadcaster/pose는 frame_id="base" (URScript 기준).
        하지만 우리 패키지는 base_link (ROS-Industrial 표준) 기준 작업 — 둘은
        Z축 180° 회전, X·Y 부호 반전. waypoint capture 시 base→base_link 변환
        필수 (memory: project_ur_base_link_vs_base.md 참조).

        frame_id가 이미 self._base이면 변환 없이 그대로 반환.
        """
        if pose_stamped.header.frame_id == self._base:
            return pose_stamped.pose, "noop"
        try:
            tf = self._tf_buffer.lookup_transform(
                self._base, pose_stamped.header.frame_id,
                Time(), self._tf_timeout,
            )
        except (LookupException, ConnectivityException, ExtrapolationException) as e:
            return None, f"TF lookup ({self._base}←{pose_stamped.header.frame_id}) 실패: {e}"
        transformed = do_transform_pose(pose_stamped.pose, tf)
        return transformed, f"OK (from {pose_stamped.header.frame_id})"

    def _resolve_base(
        self, position_mm: Vector3, rpy_deg: Vector3
    ) -> Tuple[Optional[Pose], str]:
        """입력 = base (URScript/펜던트) 기준 TCP target.
        base → self._base (ROS-Industrial base_link, Z축 180° 회전: TF 실측
        translation 0, RPY [0,0,180°]) 변환 후 tool0 target으로 변환해 반환.

        cmd/move_tcp / cmd/run_program의 source/target / 펜던트 좌표 입력 등이
        이 path. base_link 라벨 입력은 _resolve_base_link 분기 사용.

        변환 미적용 시 robot이 X·Y·rotZ 부호 반전 위치로 plan되어 ISSUE-3 발현
        (2026-05-18 단발 fix 시도 후 다른 path 회귀로 일시 revert, 본 commit에서
        모든 path 동시 일관 fix 적용).
        """
        tcp_in_base = PoseStamped()
        tcp_in_base.header.frame_id = "base"
        tcp_in_base.pose = _to_pose(position_mm, rpy_deg)
        tcp_in_self_base, status = self.transform_to_base_frame(tcp_in_base)
        if tcp_in_self_base is None:
            return None, status
        tcp_pos = (
            tcp_in_self_base.position.x,
            tcp_in_self_base.position.y,
            tcp_in_self_base.position.z,
        )
        tcp_quat = (
            tcp_in_self_base.orientation.x, tcp_in_self_base.orientation.y,
            tcp_in_self_base.orientation.z, tcp_in_self_base.orientation.w,
        )
        tool0_pos, tool0_quat = self._tcp_to_tool0(tcp_pos, tcp_quat)
        out = Pose()
        out.position.x, out.position.y, out.position.z = tool0_pos
        out.orientation.x, out.orientation.y, out.orientation.z, out.orientation.w = tool0_quat
        return out, "OK"

    def _resolve_base_link(
        self, position_mm: Vector3, rpy_deg: Vector3
    ) -> Tuple[Optional[Pose], str]:
        """입력 = self._base (ROS-Industrial base_link) 기준 TCP target.
        이미 plan frame과 동일하므로 base↔base_link 변환 없이 tool0 offset만 적용.

        주 사용처: waypoint yaml의 reference_frame="base_link" 라벨 케이스
        (capture 시점에 base→base_link 변환 후 저장된 좌표). resolve() dispatcher가
        분기해 이 메서드로 보냄.
        """
        tcp_pose = _to_pose(position_mm, rpy_deg)
        tcp_pos = (tcp_pose.position.x, tcp_pose.position.y, tcp_pose.position.z)
        tcp_quat = (
            tcp_pose.orientation.x, tcp_pose.orientation.y,
            tcp_pose.orientation.z, tcp_pose.orientation.w,
        )
        tool0_pos, tool0_quat = self._tcp_to_tool0(tcp_pos, tcp_quat)
        out = Pose()
        out.position.x, out.position.y, out.position.z = tool0_pos
        out.orientation.x, out.orientation.y, out.orientation.z, out.orientation.w = tool0_quat
        return out, "OK"

    def _tcp_to_tool0(
        self,
        tcp_pos: Tuple[float, float, float],
        tcp_quat: Tuple[float, float, float, float],
    ) -> Tuple[Tuple[float, float, float], Tuple[float, float, float, float]]:
        """TCP target (in base) → tool0 target (in base).

        tool0 frame 기준 TCP는 self._tcp_offset 만큼 떨어진 fixed transform이고,
        rotation은 동일 (tool0와 TCP는 평행). base 기준 변환:
          tool0_pos  = tcp_pos − R(tcp_quat) · tcp_offset
          tool0_quat = tcp_quat
        offset이 (0,0,0)이면 noop.
        """
        if self._tcp_offset == (0.0, 0.0, 0.0):
            return tcp_pos, tcp_quat
        rotated = _quat_rotate(tcp_quat, self._tcp_offset)
        tool0_pos = (
            tcp_pos[0] - rotated[0],
            tcp_pos[1] - rotated[1],
            tcp_pos[2] - rotated[2],
        )
        return tool0_pos, tcp_quat

    def _tool0_to_tcp(
        self,
        tool0_pos: Tuple[float, float, float],
        tool0_quat: Tuple[float, float, float, float],
    ) -> Tuple[Tuple[float, float, float], Tuple[float, float, float, float]]:
        """tool0 target (in base) → TCP target (in base). _tcp_to_tool0의 역.

          tcp_pos  = tool0_pos + R(tool0_quat) · tcp_offset
          tcp_quat = tool0_quat
        tool0와 TCP의 rotation이 동일하므로 R(tool0_quat) = R(tcp_quat)이고
        같은 offset 벡터를 같은 quaternion으로 회전 → 부호만 반전.
        """
        if self._tcp_offset == (0.0, 0.0, 0.0):
            return tool0_pos, tool0_quat
        rotated = _quat_rotate(tool0_quat, self._tcp_offset)
        tcp_pos = (
            tool0_pos[0] + rotated[0],
            tool0_pos[1] + rotated[1],
            tool0_pos[2] + rotated[2],
        )
        return tcp_pos, tool0_quat

    def _resolve_tool(
        self, position_mm: Vector3, rpy_deg: Vector3
    ) -> Tuple[Optional[Pose], str]:
        try:
            tf = self._tf_buffer.lookup_transform(
                self._base, self._tcp, Time(), self._tf_timeout
            )
        except LookupException as e:
            return None, f"TF lookup ({self._base}←{self._tcp}) 실패: {e}"

        # 현재 TCP pose
        tcp_t = tf.transform.translation
        tcp_r = tf.transform.rotation
        tcp_pos = (tcp_t.x, tcp_t.y, tcp_t.z)
        tcp_quat = (tcp_r.x, tcp_r.y, tcp_r.z, tcp_r.w)

        # delta (tool 기준)
        delta_pos = (mm_to_m(position_mm.x), mm_to_m(position_mm.y), mm_to_m(position_mm.z))
        delta_quat = rpy_to_quat(
            deg_to_rad(rpy_deg.x), deg_to_rad(rpy_deg.y), deg_to_rad(rpy_deg.z)
        )

        # 합성: T_base_target_tcp = T_base_tcp * T_delta
        # position: tcp_pos + R(tcp_quat) * delta_pos
        # orientation: tcp_quat ⊗ delta_quat
        rotated = _quat_rotate(tcp_quat, delta_pos)
        target_tcp_pos = (
            tcp_pos[0] + rotated[0], tcp_pos[1] + rotated[1], tcp_pos[2] + rotated[2],
        )
        target_tcp_quat = _quat_mul(tcp_quat, delta_quat)

        # 합성 결과는 TCP target. MoveIt에는 tool0 target으로 보내야 하므로 변환.
        # tool0_controller TF는 펜던트 TCP offset이 자동 반영된 actual TCP라 합성 입력은
        # 이미 TCP 기준. yaml의 tcp_offset_xyz_mm과 펜던트 TCP가 일치해야 정확.
        tool0_pos, tool0_quat = self._tcp_to_tool0(target_tcp_pos, target_tcp_quat)

        out = Pose()
        out.position.x, out.position.y, out.position.z = tool0_pos
        out.orientation.x, out.orientation.y, out.orientation.z, out.orientation.w = tool0_quat
        return out, "OK"
