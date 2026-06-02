"""OnRobot driver + SetGripper service wrapper 한 명령으로 띄우기.

ros2 launch onrobot_gripper_service onrobot_with_service.launch.py \
    gripper_type:=2fg7

내부 흐름:
  1. onrobot_driver/launch/onrobot.launch.py include
     → /fg_command (sub) + /fg_status (pub) + Modbus TCP 통신
  2. onrobot_gripper_service/launch/gripper_service.launch.py include
     → /ur5/set_gripper service server (FG topic 변환)

ur5_ext_control bringup은 별도. 이 launch는 gripper 전용 — 의존성 분리 유지.

출력은 한 터미널에 prefix로 합쳐짐:
  [onrobot_node-1] ...
  [gripper_service_node-2] ...

노드별 분리 터미널 원하면 tmux 같은 외부 스크립트 (이 launch 외).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    gripper_type = LaunchConfiguration("gripper_type")
    robot_ip = LaunchConfiguration("robot_ip")
    service_name = LaunchConfiguration("service_name")
    max_force_n = LaunchConfiguration("max_force_n")
    min_force_n = LaunchConfiguration("min_force_n")

    return LaunchDescription([
        # OnRobot driver 측 args
        DeclareLaunchArgument("gripper_type", default_value="2fg7"),
        DeclareLaunchArgument("robot_ip", default_value="192.168.1.1"),
        # Service wrapper 측 args
        DeclareLaunchArgument("service_name", default_value="/ur5/set_gripper"),
        DeclareLaunchArgument("max_force_n", default_value="140.0"),
        DeclareLaunchArgument("min_force_n", default_value="20.0"),

        # 1) OnRobot driver — Modbus TCP + FG topic.
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("onrobot_driver"),
                    "launch", "onrobot.launch.py",
                ]),
            ]),
            launch_arguments={
                "gripper_type": gripper_type,
                "robot_ip": robot_ip,
            }.items(),
        ),

        # 2) Service wrapper — SetGripper.srv ↔ FG topic 변환.
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource([
                PathJoinSubstitution([
                    FindPackageShare("onrobot_gripper_service"),
                    "launch", "gripper_service.launch.py",
                ]),
            ]),
            launch_arguments={
                "service_name": service_name,
                "max_force_n": max_force_n,
                "min_force_n": min_force_n,
            }.items(),
        ),
    ])
