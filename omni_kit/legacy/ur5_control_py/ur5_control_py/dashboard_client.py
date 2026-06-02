#!/usr/bin/env python3
"""
UR5 Dashboard 서비스 호출 노드.

UR의 Dashboard Server(포트 29999)는 티치펜던트 버튼을 원격으로 누르는 기능을 제공함.
이 노드는 대표적인 3개 서비스를 argparse로 선택 호출:

  --cmd play              프로그램 실행 (External Control 재연결 시 유용)
  --cmd stop              프로그램 정지
  --cmd program_running   프로그램 실행 상태 조회

사용 예:
  ros2 run ur5_control_py dashboard_client --cmd play
  ros2 run ur5_control_py dashboard_client --cmd program_running

서비스 타입:
  play, stop         → std_srvs/srv/Trigger (단순 실행)
  program_running    → ur_dashboard_msgs/srv/IsProgramRunning (상태 조회)

실기 전환 시: 코드 변경 없음. IP만 드라이버 실행 명령에서 바꾸면 동일 동작.
"""

import argparse
import sys
from typing import Optional

import rclpy
from rclpy.node import Node
from std_srvs.srv import Trigger
from ur_dashboard_msgs.srv import IsProgramRunning


# 서비스 이름 상수화 (오타 방지 + 실기/시뮬 공통)
SVC_PLAY = '/dashboard_client/play'
SVC_STOP = '/dashboard_client/stop'
SVC_PROGRAM_RUNNING = '/dashboard_client/program_running'

# 서비스 대기 타임아웃 (초)
SERVICE_TIMEOUT = 5.0


class UR5DashboardClient(Node):
    def __init__(self) -> None:
        super().__init__('ur5_dashboard_client')

    # ---------- 공통 헬퍼 ----------

    def _wait_for_service(self, client, service_name: str) -> bool:
        """서비스 서버 존재 확인. 없으면 에러 로그."""
        self.get_logger().info(f'서비스 대기 중: {service_name}')
        if not client.wait_for_service(timeout_sec=SERVICE_TIMEOUT):
            self.get_logger().error(
                f'서비스 응답 없음: {service_name}\n'
                '드라이버가 떠있는지, External Control이 연결됐는지 확인.'
            )
            return False
        return True

    # ---------- Trigger 타입 서비스 (play, stop) ----------

    def call_trigger(self, service_name: str) -> bool:
        """std_srvs/Trigger 타입 서비스 호출 (play, stop 등)."""
        client = self.create_client(Trigger, service_name)

        if not self._wait_for_service(client, service_name):
            return False

        # Trigger는 Request가 비어있음
        req = Trigger.Request()
        future = client.call_async(req)
        rclpy.spin_until_future_complete(self, future, timeout_sec=SERVICE_TIMEOUT)

        if future.result() is None:
            self.get_logger().error('응답 타임아웃.')
            return False

        resp = future.result()
        if resp.success:
            self.get_logger().info(f'✅ 성공: {resp.message}')
        else:
            self.get_logger().error(f'❌ 실패: {resp.message}')
        return resp.success

    # ---------- IsProgramRunning 타입 서비스 ----------

    def call_program_running(self) -> Optional[bool]:
        """프로그램 실행 중 여부 조회.

        Returns:
            - True/False: 조회 성공 (program_running 값)
            - None: 조회 자체 실패
        """
        client = self.create_client(IsProgramRunning, SVC_PROGRAM_RUNNING)

        if not self._wait_for_service(client, SVC_PROGRAM_RUNNING):
            return None

        req = IsProgramRunning.Request()
        future = client.call_async(req)
        rclpy.spin_until_future_complete(self, future, timeout_sec=SERVICE_TIMEOUT)

        if future.result() is None:
            self.get_logger().error('응답 타임아웃.')
            return None

        resp = future.result()

        # 2중 체크: success (호출 자체) + program_running (실제 상태)
        if not resp.success:
            self.get_logger().error(
                f'Dashboard 호출 실패. answer="{resp.answer}"'
            )
            return None

        self.get_logger().info(
            f'프로그램 상태: '
            f'running={resp.program_running}, answer="{resp.answer}"'
        )
        return resp.program_running


def main() -> None:
    # argparse로 서브커맨드 선택
    parser = argparse.ArgumentParser(
        description='UR5 Dashboard Client (play/stop/program_running)'
    )
    parser.add_argument(
        '--cmd',
        required=True,
        choices=['play', 'stop', 'program_running'],
        help='실행할 dashboard 명령',
    )
    # ros2 run은 rclpy 인자도 같이 넘기므로 unknown 허용
    args, _unknown = parser.parse_known_args()

    rclpy.init()
    node = UR5DashboardClient()

    try:
        if args.cmd == 'play':
            success = node.call_trigger(SVC_PLAY)
            sys.exit(0 if success else 1)
        elif args.cmd == 'stop':
            success = node.call_trigger(SVC_STOP)
            sys.exit(0 if success else 1)
        elif args.cmd == 'program_running':
            result = node.call_program_running()
            sys.exit(0 if result is not None else 1)

    except KeyboardInterrupt:
        node.get_logger().info('사용자 중단.')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()