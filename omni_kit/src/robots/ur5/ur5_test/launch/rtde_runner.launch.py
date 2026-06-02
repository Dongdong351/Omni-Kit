"""rtde_runner launch.

⚠ ur_control.launch.py를 띄우지 않은 상태에서 실행할 것.
펜던트는 빈 상태(stop program). ur_rtde가 자체 control 프로그램을 1번 push함.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    default_yaml = PathJoinSubstitution(
        [FindPackageShare("ur5_test"), "config", "test_points.yaml"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "robot_ip", default_value="192.168.1.102",
            description="UR5 controller IP",
        ),
        DeclareLaunchArgument(
            "test_points_yaml", default_value=default_yaml,
            description="test_points.yaml 경로",
        ),
        DeclareLaunchArgument("joint_speed", default_value="0.3"),
        DeclareLaunchArgument("joint_accel", default_value="0.5"),
        DeclareLaunchArgument("tcp_speed",   default_value="0.05"),
        DeclareLaunchArgument("tcp_accel",   default_value="0.3"),
        DeclareLaunchArgument("auto_stop_sec", default_value="2.0"),
        Node(
            package="ur5_test",
            executable="rtde_runner",
            name="rtde_runner",
            output="screen",
            emulate_tty=True,
            parameters=[{
                "robot_ip":         LaunchConfiguration("robot_ip"),
                "test_points_yaml": LaunchConfiguration("test_points_yaml"),
                "joint_speed":      LaunchConfiguration("joint_speed"),
                "joint_accel":      LaunchConfiguration("joint_accel"),
                "tcp_speed":        LaunchConfiguration("tcp_speed"),
                "tcp_accel":        LaunchConfiguration("tcp_accel"),
                "auto_stop_sec":    LaunchConfiguration("auto_stop_sec"),
            }],
        ),
    ])
