"""URsim 모드 wrapper. bringup.launch.py를 robot_ip=192.168.56.101로 호출.

사용 전: 별도 터미널에서 URsim 도커 기동
  ros2 run ur_client_library start_ursim.sh -m ur5 -v 3.14.3 -d

bringup에 통합된 web_bridge도 URSim 모드에서 동일하게 동반 기동.
broker 인증이 필요하면 mqtt_password (또는 enable_web_bridge:=false)를 명시.

예) URSim + EC2 broker 연동:
  ros2 launch ur5_ext_control sim.launch.py mqtt_password:=<PW>

예) URSim만 띄우고 broker 분리 (로컬 디버그):
  ros2 launch ur5_ext_control sim.launch.py enable_web_bridge:=false
"""

import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    declared = [
        DeclareLaunchArgument("robot_ip", default_value="192.168.56.101"),
        DeclareLaunchArgument("launch_rviz", default_value="true"),
        # web_bridge / broker 관련 — bringup으로 forward. 미명시면 bringup default 적용.
        DeclareLaunchArgument("enable_web_bridge", default_value="true"),
        DeclareLaunchArgument("broker_host", default_value="k14s303.p.ssafy.io"),
        DeclareLaunchArgument("broker_port", default_value="443"),
        DeclareLaunchArgument(
            "mqtt_username",
            default_value=os.environ.get("MQTT_USERNAME", "omnikit")),
        # .env(env_file) → 컨테이너 환경변수 MQTT_PASSWORD 로 자동 주입.
        DeclareLaunchArgument(
            "mqtt_password",
            default_value=os.environ.get("MQTT_PASSWORD", "")),
        DeclareLaunchArgument("mqtt_transport", default_value="websockets"),
        DeclareLaunchArgument("mqtt_ws_path", default_value="/mqtt"),
        DeclareLaunchArgument("robot_id", default_value="2019350996"),
    ]

    bringup = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("ur5_ext_control"), "launch", "bringup.launch.py"]
            )
        ),
        launch_arguments={
            "robot_ip": LaunchConfiguration("robot_ip"),
            "ur_type": "ur5",
            "use_fake_hardware": "false",
            "launch_rviz": LaunchConfiguration("launch_rviz"),
            "enable_web_bridge": LaunchConfiguration("enable_web_bridge"),
            "broker_host": LaunchConfiguration("broker_host"),
            "broker_port": LaunchConfiguration("broker_port"),
            "mqtt_username": LaunchConfiguration("mqtt_username"),
            "mqtt_password": LaunchConfiguration("mqtt_password"),
            "mqtt_transport": LaunchConfiguration("mqtt_transport"),
            "mqtt_ws_path": LaunchConfiguration("mqtt_ws_path"),
            "robot_id": LaunchConfiguration("robot_id"),
        }.items(),
    )

    return LaunchDescription(declared + [bringup])
