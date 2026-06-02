#!/usr/bin/env python3
"""
UR5 /joint_states 토픽 구독해서 6개 조인트 상태를 로그로 출력.

- 시뮬(URSim) + 실기 동일 코드로 동작해야 함
- TM30S joint_reader와 거의 동일 구조, 조인트 이름만 다름

UR5 조인트 네이밍 컨벤션:
  shoulder_pan_joint, shoulder_lift_joint, elbow_joint,
  wrist_1_joint, wrist_2_joint, wrist_3_joint
"""

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState


class UR5JointReader(Node):
    def __init__(self) -> None:
        super().__init__('ur5_joint_reader')
        self.sub = self.create_subscription(
            JointState,
            '/joint_states',
            self.callback,
            10,
        )
        self.get_logger().info('UR5 Joint Reader started. /joint_states 구독 중...')
        self.msg_count = 0

    def callback(self, msg: JointState) -> None:
        self.msg_count += 1
        # UR은 125Hz로 오는 걸 그대로 출력하면 로그 쏟아짐 → 25개마다 한 번 (≈ 5Hz)
        if self.msg_count % 25 != 0:
            return

        # UR는 /joint_states의 순서가 섞여 올 수 있음 (shoulder_pan이 마지막에 오는 등)
        # → name-position 쌍으로 묶어서 출력
        pairs = list(zip(msg.name, msg.position))
        line = ' | '.join(f'{n}: {p:+.3f}' for n, p in pairs)
        self.get_logger().info(f'[{self.msg_count}] {line}')


def main() -> None:
    rclpy.init()
    node = UR5JointReader()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info('종료 요청됨 (Ctrl+C).')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()