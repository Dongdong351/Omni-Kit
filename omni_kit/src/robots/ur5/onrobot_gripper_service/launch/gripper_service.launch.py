"""onrobot_gripper_service 단독 실행 launch.

OnRobot driver는 별도로 띄움:
  ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7

그 위에:
  ros2 launch onrobot_gripper_service gripper_service.launch.py

또는 이 launch에 포함하는 형태도 가능 (옵션).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    service_name = LaunchConfiguration("service_name")
    max_force_n = LaunchConfiguration("max_force_n")
    min_force_n = LaunchConfiguration("min_force_n")
    grip_timeout_sec = LaunchConfiguration("grip_timeout_sec")

    return LaunchDescription([
        DeclareLaunchArgument("service_name", default_value="/ur5/set_gripper"),
        DeclareLaunchArgument("max_force_n", default_value="140.0"),
        DeclareLaunchArgument("min_force_n", default_value="20.0"),
        DeclareLaunchArgument("grip_timeout_sec", default_value="5.0"),
        Node(
            package="onrobot_gripper_service",
            executable="gripper_service_node",
            name="onrobot_gripper_service_node",
            parameters=[{
                "service_name": service_name,
                "max_force_n": max_force_n,
                "min_force_n": min_force_n,
                "grip_timeout_sec": grip_timeout_sec,
            }],
            output="screen",
        ),
    ])
