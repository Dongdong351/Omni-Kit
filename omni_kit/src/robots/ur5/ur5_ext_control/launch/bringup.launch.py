"""ur_robot_driver(External Control) + MoveIt2(Pilz+OMPL) + ext_control_node.

펜던트 측 전제:
  - External Control URCap 설치 + ROS PC IP 등록 + 프로그램 Play 상태
  - URsim에서도 동일 (VNC로 접속해서 Play)

URsim은 별도 터미널에서 기동:
  ros2 run ur_client_library start_ursim.sh -m ur5 -v 3.14.3
  http://192.168.56.101:6080/vnc.html
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    declared = [
        DeclareLaunchArgument(
            "robot_ip", default_value="192.168.56.101",
            description="URsim 도커 기본 192.168.56.101, 실로봇 192.168.1.11"),
        DeclareLaunchArgument(
            "ur_type", default_value="ur5",
            choices=["ur3", "ur5", "ur10", "ur3e", "ur5e", "ur10e", "ur12e"]),
        DeclareLaunchArgument("use_fake_hardware", default_value="false"),
        DeclareLaunchArgument("launch_rviz", default_value="true"),
        DeclareLaunchArgument(
            "moveit_joint_limits_file", default_value="joint_limits_tight.yaml"),
        DeclareLaunchArgument(
            "enable_gripper", default_value="true",
            description="OnRobot 2FG gripper service (onrobot_gripper_service) 동반 기동"),
        DeclareLaunchArgument(
            "gripper_type", default_value="2fg7",
            description="OnRobot gripper 모델 — 2fg7 / 2fg14 등"),
        DeclareLaunchArgument(
            "gripper_ip", default_value="192.168.1.1",
            description="OnRobot 컴퓨트박스 IP. UR5 펜던트와 같은 서브넷"),
        # web_bridge (MQTT broker ↔ ROS) — frontend/backend 연동용
        DeclareLaunchArgument(
            "enable_web_bridge", default_value="true",
            description="web_bridge_node 동반 기동 (frontend/backend ↔ MQTT broker)"),
        DeclareLaunchArgument(
            "broker_host", default_value="k14s303.p.ssafy.io",
            description="MQTT broker host. 운영=EC2(k14s303), 로컬 mosquitto면 localhost"),
        DeclareLaunchArgument(
            "broker_port", default_value="443",
            description="WSS=443 (Nginx) / TCP=1883"),
        DeclareLaunchArgument(
            "mqtt_username",
            default_value=os.environ.get("MQTT_USERNAME", "omnikit")),
        # .env(env_file) → 컨테이너 환경변수 MQTT_PASSWORD 로 자동 주입.
        # launch arg 명시하면 그게 우선. 빈 값이면 broker 인증 실패.
        DeclareLaunchArgument(
            "mqtt_password",
            default_value=os.environ.get("MQTT_PASSWORD", ""),
            description="broker 인증 패스워드. .env의 MQTT_PASSWORD 자동 fallback"),
        DeclareLaunchArgument(
            "mqtt_transport", default_value="websockets",
            description="tcp (1883 평문) | websockets (Nginx WSS 443)"),
        DeclareLaunchArgument(
            "mqtt_ws_path", default_value="/mqtt"),
        DeclareLaunchArgument(
            "robot_id", default_value="2019350996",
            description="MQTT 토픽 prefix. UR5 시리얼 그대로"),
    ]

    robot_ip = LaunchConfiguration("robot_ip")
    ur_type = LaunchConfiguration("ur_type")
    use_fake_hardware = LaunchConfiguration("use_fake_hardware")
    launch_rviz = LaunchConfiguration("launch_rviz")
    moveit_joint_limits_file = LaunchConfiguration("moveit_joint_limits_file")
    enable_gripper = LaunchConfiguration("enable_gripper")
    gripper_type = LaunchConfiguration("gripper_type")
    gripper_ip = LaunchConfiguration("gripper_ip")
    enable_web_bridge = LaunchConfiguration("enable_web_bridge")

    # 1) ur_robot_driver — External Control 모드
    ur_control = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("ur_robot_driver"), "launch", "ur_control.launch.py"]
            )
        ),
        launch_arguments={
            "ur_type": ur_type,
            "robot_ip": robot_ip,
            "use_fake_hardware": use_fake_hardware,
            "launch_rviz": "false",          # MoveIt RViz를 따로 띄움
            "launch_dashboard_client": "true",
            "initial_joint_controller": "scaled_joint_trajectory_controller",
            "activate_joint_controller": "true",
        }.items(),
    )

    # 2) MoveIt2 + Pilz pipeline
    moveit_pilz = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("ur5_ext_control"), "launch", "moveit_pilz.launch.py"]
            )
        ),
        launch_arguments={
            "ur_type": ur_type,
            "launch_rviz": launch_rviz,
            "moveit_joint_limits_file": moveit_joint_limits_file,
        }.items(),
    )

    # 3) ext_control_node — Action server
    ext_control_params = PathJoinSubstitution(
        [FindPackageShare("ur5_ext_control"), "config", "ext_control_params.yaml"]
    )
    ext_control_node = Node(
        package="ur5_ext_control",
        executable="ext_control_node",
        name="ext_control_node",
        output="screen",
        emulate_tty=True,
        parameters=[ext_control_params],
    )

    # 4) OnRobot gripper service — enable_gripper=true일 때만.
    #    onrobot_driver(FGCommand/FGStatus topic) + gripper_service_node(SetGripper.srv) 둘 다 include.
    gripper = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("onrobot_gripper_service"),
                 "launch", "onrobot_with_service.launch.py"]
            )
        ),
        launch_arguments={
            "gripper_type": gripper_type,
            "robot_ip": gripper_ip,
        }.items(),
        condition=IfCondition(enable_gripper),
    )

    # 5) web_bridge — MQTT broker ↔ ROS 양방향 어댑터. enable_web_bridge=true일 때만.
    #    broker config는 bringup 인자로 받아 web_bridge.launch.py에 전달.
    web_bridge = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("web_bridge"), "launch", "web_bridge.launch.py"]
            )
        ),
        launch_arguments={
            "broker_host": LaunchConfiguration("broker_host"),
            "broker_port": LaunchConfiguration("broker_port"),
            "mqtt_username": LaunchConfiguration("mqtt_username"),
            "mqtt_password": LaunchConfiguration("mqtt_password"),
            "mqtt_transport": LaunchConfiguration("mqtt_transport"),
            "mqtt_ws_path": LaunchConfiguration("mqtt_ws_path"),
            "robot_id": LaunchConfiguration("robot_id"),
        }.items(),
        condition=IfCondition(enable_web_bridge),
    )

    return LaunchDescription(
        declared + [ur_control, moveit_pilz, ext_control_node, gripper, web_bridge])
