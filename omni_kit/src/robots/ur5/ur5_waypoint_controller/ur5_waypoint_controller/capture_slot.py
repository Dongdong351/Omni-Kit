"""슬롯 측정 도우미 CLI.

사용:
    ros2 run ur5_waypoint_controller capture_slot pick_1
    → 현재 /joint_states를 읽어 config/slots.yaml의 pick_1 항목에 기록

펜던트 Free Drive로 자세 잡고 위 명령 한 번 실행 → 다음 슬롯 → 반복.
"""

import argparse
import sys
from pathlib import Path

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState

import yaml

from ur5_waypoint_controller.slot_loader import JOINT_NAMES


def _format_joint_list(joints):
    return "[" + ", ".join(f"{j:.6f}" for j in joints) + "]"


class _Capturer(Node):
    def __init__(self):
        super().__init__("slot_capturer")
        self._latest = None
        self.create_subscription(JointState, "/joint_states", self._on_state, 10)

    def _on_state(self, msg: JointState):
        try:
            mapping = dict(zip(msg.name, msg.position))
            self._latest = [mapping[name] for name in JOINT_NAMES]
        except KeyError:
            pass

    def wait_one(self, timeout_sec: float = 5.0):
        deadline = self.get_clock().now().nanoseconds + int(timeout_sec * 1e9)
        while rclpy.ok() and self._latest is None:
            rclpy.spin_once(self, timeout_sec=0.1)
            if self.get_clock().now().nanoseconds > deadline:
                return None
        return self._latest


def main():
    parser = argparse.ArgumentParser(description="Capture current /joint_states into slots.yaml")
    parser.add_argument("slot_name",
                        help="슬롯 이름. 예: pick_1, place_3")
    parser.add_argument("--yaml",
                        default=None,
                        help="slots.yaml 경로 (기본: 패키지 share의 config/slots.yaml)")
    args = parser.parse_args()

    if not (args.slot_name.startswith("pick_") or args.slot_name.startswith("place_")):
        print(f"slot_name은 pick_<n> 또는 place_<n> 형식이어야 함 (got {args.slot_name!r})",
              file=sys.stderr)
        sys.exit(1)

    yaml_path = Path(args.yaml) if args.yaml else _default_yaml_path()
    if not yaml_path.exists():
        print(f"slots.yaml 파일이 없음: {yaml_path}", file=sys.stderr)
        sys.exit(1)

    rclpy.init()
    cap = _Capturer()
    try:
        joint = cap.wait_one()
        if joint is None:
            print("/joint_states 미수신 — 드라이버가 떠있는지 확인", file=sys.stderr)
            sys.exit(2)

        with yaml_path.open("r") as f:
            data = yaml.safe_load(f) or {}

        section_key = "pick_slots" if args.slot_name.startswith("pick_") else "place_slots"
        section = data.setdefault(section_key, {})
        section[args.slot_name] = {"joint": joint}

        with yaml_path.open("w") as f:
            yaml.safe_dump(data, f, sort_keys=False, default_flow_style=None)

        print(f"[OK] {args.slot_name} = {_format_joint_list(joint)}")
        print(f"     written to {yaml_path}")
    finally:
        cap.destroy_node()
        rclpy.shutdown()


def _default_yaml_path() -> Path:
    """패키지 share의 config/slots.yaml. 빌드 후엔 install/share에 복사된 것이 보임."""
    try:
        from ament_index_python.packages import get_package_share_directory
        share = Path(get_package_share_directory("ur5_waypoint_controller"))
        return share / "config" / "slots.yaml"
    except Exception:
        # fallback: src 트리
        return Path(__file__).resolve().parents[2] / "config" / "slots.yaml"


if __name__ == "__main__":
    main()
