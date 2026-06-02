#!/usr/bin/env python3
"""
TM30S /joint_states 토픽 구독해서 6개 조인트 상태를 로그로 출력.

- fake 모드: 드라이버 내부 fake publisher의 더미 데이터를 받음
- 실기 모드: 실제 로봇의 조인트 각도를 받음

UR5 joint_reader와 동일 구조, 차이점은 joint name (joint_1~joint_6 vs shoulder_pan_joint 등).
"""

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState


class TMJointReader(Node):
    def __init__(self) -> None:
        super().__init__('tm_joint_reader')
        self.sub = self.create_subscription(
            JointState,
            '/joint_states',
            self.callback,
            10,
        )
        self.get_logger().info('TM Joint Reader started. /joint_states 구독 중...')
        self.msg_count = 0

    def callback(self, msg: JointState) -> None:
        self.msg_count += 1
        # 165Hz로 오는 걸 그대로 출력하면 로그가 쏟아짐 → 30개마다 한 번 (≈ 5Hz)
        if self.msg_count % 30 != 0:
            return

        pairs = zip(msg.name, msg.position)
        line = ' | '.join(f'{n}: {p:+.3f}' for n, p in pairs)
        self.get_logger().info(f'[{self.msg_count}] {line}')


def main() -> None:
    rclpy.init()
    node = TMJointReader()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info('종료 요청됨 (Ctrl+C).')
    finally:
        node.destroy_node()
        # rclpy가 이미 shutdown 됐는지 확인 후 호출
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()