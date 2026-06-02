"""ur5_ext_control/moveit_pilz launch를 include하고, robot_state_publisher / joint_state_publisher /
compare_node를 함께 띄움.

전제: voice_robot 컨테이너에 X11 forwarding이 없어서 docker 안 RViz는 안 뜸.
       대신 컨테이너가 --network=host로 떠 있어 host에서 RViz를 띄우면 같은 DDS로 통신.

사용 (2 터미널):

  [터미널 1 — voice_robot docker 안]
    ros2 launch ur5_planner_compare compare.launch.py
    → robot_state_publisher + joint_state_publisher + move_group(Pilz+OMPL) + compare_node

  [터미널 2 — host]
    source /opt/ros/humble/setup.bash
    rviz2
    → Add → RobotModel (topic: /robot_description)
    → Add → MarkerArray (topic: /planner_compare/markers)
    → Fixed Frame: world (또는 base_link)
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import (
    Command,
    FindExecutable,
    LaunchConfiguration,
    PathJoinSubstitution,
)
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    declared = [
        DeclareLaunchArgument("ompl_attempts", default_value="5"),
        DeclareLaunchArgument("loop_period_sec", default_value="8.0"),
        DeclareLaunchArgument("allowed_planning_time", default_value="5.0"),
    ]

    # ── robot_description (xacro) ──────────────────────────────────────
    # moveit_pilz.launch.py가 move_group에 넘기는 robot_description과 동일한 인자로 빌드
    # → robot_state_publisher가 publish하는 robot_description / tf가 move_group의 기대와 일치.
    description_share = FindPackageShare("ur_description")
    ur_type = "ur5"

    robot_description_content = Command(
        [
            PathJoinSubstitution([FindExecutable(name="xacro")]),
            " ",
            PathJoinSubstitution([description_share, "urdf", "ur.urdf.xacro"]),
            " ", "name:=ur",
            " ", "ur_type:=", ur_type,
            " ", "prefix:=",
            " ", "robot_ip:=xxx.yyy.zzz.www",
            " ", "script_filename:=ros_control.urscript",
            " ", "input_recipe_filename:=rtde_input_recipe.txt",
            " ", "output_recipe_filename:=rtde_output_recipe.txt",
            " ", "joint_limit_params:=",
            PathJoinSubstitution([description_share, "config", ur_type, "joint_limits.yaml"]),
            " ", "kinematics_params:=",
            PathJoinSubstitution(
                [description_share, "config", ur_type, "default_kinematics.yaml"]
            ),
            " ", "physical_params:=",
            PathJoinSubstitution(
                [description_share, "config", ur_type, "physical_parameters.yaml"]
            ),
            " ", "visual_params:=",
            PathJoinSubstitution(
                [description_share, "config", ur_type, "visual_parameters.yaml"]
            ),
            " ", "safety_limits:=true",
            " ", "safety_pos_margin:=0.15",
            " ", "safety_k_position:=20",
        ]
    )

    rsp = Node(
        package="robot_state_publisher",
        executable="robot_state_publisher",
        name="robot_state_publisher",
        output="screen",
        parameters=[
            {"robot_description": ParameterValue(robot_description_content, value_type=str)}
        ],
    )

    # joint_state_publisher (GUI 없이) — robot_description 의 joint 목록을 보고
    # default position(0)으로 /joint_states publish → robot_state_publisher가 tf 채움
    jsp = Node(
        package="joint_state_publisher",
        executable="joint_state_publisher",
        name="joint_state_publisher",
        output="screen",
    )

    # ── move_group + Pilz multi-pipeline (ur5_ext_control 자산 재사용) ───
    moveit_pilz = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [
                    FindPackageShare("ur5_ext_control"),
                    "launch",
                    "moveit_pilz.launch.py",
                ]
            )
        ),
        # docker 측 RViz 비활성 — host에서 별도 띄움
        launch_arguments={"launch_rviz": "false"}.items(),
    )

    compare = Node(
        package="ur5_planner_compare",
        executable="compare_node",
        name="planner_compare_node",
        output="screen",
        parameters=[
            {
                "ompl_attempts": LaunchConfiguration("ompl_attempts"),
                "loop_period_sec": LaunchConfiguration("loop_period_sec"),
                "allowed_planning_time": LaunchConfiguration("allowed_planning_time"),
            }
        ],
    )

    return LaunchDescription(declared + [rsp, jsp, moveit_pilz, compare])
