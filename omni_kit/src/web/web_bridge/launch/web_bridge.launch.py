"""web_bridge_node 단독 실행 launch.

사용 예 (컨테이너 안):
  ros2 launch web_bridge web_bridge.launch.py \\
    broker_host:=k14s303.p.ssafy.io broker_port:=443 \\
    mqtt_transport:=websockets mqtt_username:=omnikit mqtt_password:=<PW>

ext_control과 같이 띄울 때는 ur5_ext_control bringup.launch.py의
enable_web_bridge 인자(default true)를 활용.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    pkg_share = get_package_share_directory("web_bridge")
    default_params = os.path.join(pkg_share, "config", "web_bridge_params.yaml")

    declared = [
        DeclareLaunchArgument("broker_host", default_value="localhost"),
        DeclareLaunchArgument("broker_port", default_value="1883"),
        DeclareLaunchArgument("robot_id", default_value="2019350996"),
        DeclareLaunchArgument(
            "mqtt_username",
            default_value=os.environ.get("MQTT_USERNAME", "")),
        # .env(env_file) → 컨테이너 환경변수 MQTT_PASSWORD 로 자동 주입.
        # launch arg 명시하면 그게 우선.
        DeclareLaunchArgument(
            "mqtt_password",
            default_value=os.environ.get("MQTT_PASSWORD", "")),
        # tcp(평문 1883) | websockets(Nginx WSS 443 → /mqtt). 운영은 websockets.
        DeclareLaunchArgument("mqtt_transport", default_value="tcp"),
        DeclareLaunchArgument("mqtt_ws_path", default_value="/mqtt"),
        DeclareLaunchArgument("params_file", default_value=default_params),
        DeclareLaunchArgument("log_level", default_value="info"),
    ]

    # ROS2 launch가 LaunchConfiguration 값을 type-coerce — robot_id가 숫자 시리얼이라
    # INTEGER로 해석되어 declare_parameter(STRING)와 충돌. ParameterValue로 강제.
    bridge_node = Node(
        package="web_bridge",
        executable="web_bridge_node",
        name="web_bridge_node",
        output="screen",
        parameters=[
            LaunchConfiguration("params_file"),
            {
                "broker_host": LaunchConfiguration("broker_host"),
                "broker_port": ParameterValue(
                    LaunchConfiguration("broker_port"), value_type=int),
                "robot_id": ParameterValue(
                    LaunchConfiguration("robot_id"), value_type=str),
                "mqtt_username": LaunchConfiguration("mqtt_username"),
                "mqtt_password": LaunchConfiguration("mqtt_password"),
                "mqtt_transport": LaunchConfiguration("mqtt_transport"),
                "mqtt_ws_path": LaunchConfiguration("mqtt_ws_path"),
            },
        ],
        arguments=["--ros-args", "--log-level", LaunchConfiguration("log_level")],
    )

    return LaunchDescription(declared + [bridge_node])
