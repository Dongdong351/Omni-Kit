"""Launch the ur5_arm_driver_node.

Usage:
    source ~/ros_lab.sh && source install/setup.bash
    ros2 launch ur5_arm_driver ur5_arm_driver.launch.py            # URSim default
    ros2 launch ur5_arm_driver ur5_arm_driver.launch.py robot_ip:=192.168.1.10
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    return LaunchDescription([
        DeclareLaunchArgument(
            "robot_ip",
            default_value="127.0.0.1",
            description="UR5 controller IP. URSim on localhost = 127.0.0.1.",
        ),
        DeclareLaunchArgument(
            "auto_connect",
            default_value="true",
            description="If true, connect to the robot at startup.",
        ),
        Node(
            package="ur5_arm_driver",
            executable="ur5_arm_driver_node",
            name="ur5_arm_driver_node",
            output="screen",
            parameters=[{
                "robot_ip": LaunchConfiguration("robot_ip"),
                "auto_connect": LaunchConfiguration("auto_connect"),
            }],
        ),
    ])
