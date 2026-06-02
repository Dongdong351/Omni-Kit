"""ur_moveit_config를 베이스로 OMPL + Pilz 파이프라인을 동시에 띄우는 launch.

ur_moveit_config의 stock launch는 OMPL만 등록하므로, 본 파일에서 동일한 URDF/SRDF
로딩 흐름을 따라가되 planning pipelines에 pilz를 추가한다.

핵심 차이점 (vs ur_moveit_config/launch/ur_moveit.launch.py):
  - planning_pipelines: ["ompl", "pilz"]  (default = pilz)
  - robot_description_planning에 pilz_cartesian_limits 병합
  - moveit_joint_limits_file 인자로 우리 ur5_ext_control/config/joint_limits_tight.yaml 가능
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import (
    Command,
    FindExecutable,
    LaunchConfiguration,
    PathJoinSubstitution,
)
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare
from ur_moveit_config.launch_common import load_yaml


def launch_setup(context, *args, **kwargs):
    ur_type = LaunchConfiguration("ur_type")
    safety_limits = LaunchConfiguration("safety_limits")
    safety_pos_margin = LaunchConfiguration("safety_pos_margin")
    safety_k_position = LaunchConfiguration("safety_k_position")
    description_package = LaunchConfiguration("description_package")
    description_file = LaunchConfiguration("description_file")
    moveit_config_package = LaunchConfiguration("moveit_config_package")
    moveit_config_file = LaunchConfiguration("moveit_config_file")
    moveit_joint_limits_file = LaunchConfiguration("moveit_joint_limits_file")
    prefix = LaunchConfiguration("prefix")
    use_sim_time = LaunchConfiguration("use_sim_time")
    launch_rviz = LaunchConfiguration("launch_rviz")

    # ── URDF (xacro) ────────────────────────────────────────────────────
    joint_limit_params = PathJoinSubstitution(
        [FindPackageShare(description_package), "config", ur_type, "joint_limits.yaml"]
    )
    kinematics_params = PathJoinSubstitution(
        [FindPackageShare(description_package), "config", ur_type, "default_kinematics.yaml"]
    )
    physical_params = PathJoinSubstitution(
        [FindPackageShare(description_package), "config", ur_type, "physical_parameters.yaml"]
    )
    visual_params = PathJoinSubstitution(
        [FindPackageShare(description_package), "config", ur_type, "visual_parameters.yaml"]
    )

    robot_description_content = Command(
        [
            PathJoinSubstitution([FindExecutable(name="xacro")]),
            " ",
            PathJoinSubstitution(
                [FindPackageShare(description_package), "urdf", description_file]
            ),
            " ", "robot_ip:=xxx.yyy.zzz.www",
            " ", "joint_limit_params:=", joint_limit_params,
            " ", "kinematics_params:=", kinematics_params,
            " ", "physical_params:=", physical_params,
            " ", "visual_params:=", visual_params,
            " ", "safety_limits:=", safety_limits,
            " ", "safety_pos_margin:=", safety_pos_margin,
            " ", "safety_k_position:=", safety_k_position,
            " ", "name:=ur",
            " ", "ur_type:=", ur_type,
            " ", "script_filename:=ros_control.urscript",
            " ", "input_recipe_filename:=rtde_input_recipe.txt",
            " ", "output_recipe_filename:=rtde_output_recipe.txt",
            " ", "prefix:=", prefix, " ",
        ]
    )
    robot_description = {
        "robot_description": ParameterValue(robot_description_content, value_type=str)
    }

    # ── SRDF ────────────────────────────────────────────────────────────
    robot_description_semantic_content = Command(
        [
            PathJoinSubstitution([FindExecutable(name="xacro")]),
            " ",
            PathJoinSubstitution(
                [FindPackageShare(moveit_config_package), "srdf", moveit_config_file]
            ),
            " ", "name:=ur",
            " ", "prefix:=", prefix, " ",
        ]
    )
    robot_description_semantic = {
        "robot_description_semantic": robot_description_semantic_content
    }

    # ── Kinematics ──────────────────────────────────────────────────────
    robot_description_kinematics = PathJoinSubstitution(
        [FindPackageShare(moveit_config_package), "config", "kinematics.yaml"]
    )

    # ── Joint limits + Pilz cartesian limits 병합 ───────────────────────
    # Pilz는 group(ur_manipulator) 안의 모든 joint에 max_acceleration이 정의되어
    # 있어야 동작. ur_moveit_config의 기본 joint_limits.yaml이 그걸 다 채우므로
    # 그것을 베이스로 깔고, 우리 tight version(position 좁히기)을 deep merge.
    joint_limits_file = str(moveit_joint_limits_file.perform(context))

    base_jl = load_yaml("ur_moveit_config", "config/joint_limits.yaml") or {}

    override_jl = {}
    if joint_limits_file and joint_limits_file != "joint_limits.yaml":
        # ur5_ext_control/config 안에서 우리 tight version 찾기
        try:
            override_jl = load_yaml(
                "ur5_ext_control", os.path.join("config", joint_limits_file)
            ) or {}
        except FileNotFoundError:
            override_jl = {}

    merged_joint_limits = {"joint_limits": dict(base_jl.get("joint_limits", {}))}
    for jname, jconf in override_jl.get("joint_limits", {}).items():
        if jname in merged_joint_limits["joint_limits"]:
            merged_joint_limits["joint_limits"][jname].update(jconf)
        else:
            merged_joint_limits["joint_limits"][jname] = dict(jconf)

    pilz_cart_limits = (
        load_yaml("ur5_ext_control", "config/pilz_cartesian_limits.yaml") or {}
    )

    robot_description_planning = {"robot_description_planning": {}}
    robot_description_planning["robot_description_planning"].update(merged_joint_limits)
    if pilz_cart_limits:
        robot_description_planning["robot_description_planning"].update(pilz_cart_limits)

    # 디버그: 어떤 joint에 acceleration limit이 들어갔는지 launch 로그에 노출
    print(
        "[moveit_pilz.launch] joint_limits keys:",
        sorted(merged_joint_limits["joint_limits"].keys()),
    )
    print(
        "[moveit_pilz.launch] cartesian_limits keys:",
        list(pilz_cart_limits.get("cartesian_limits", {}).keys()),
    )

    # ── Planning pipelines: OMPL + Pilz ─────────────────────────────────
    ompl_planning_yaml = load_yaml("ur_moveit_config", "config/ompl_planning.yaml")
    ompl_pipeline = {
        "planning_plugin": "ompl_interface/OMPLPlanner",
        "request_adapters": (
            "default_planner_request_adapters/AddTimeOptimalParameterization "
            "default_planner_request_adapters/FixWorkspaceBounds "
            "default_planner_request_adapters/FixStartStateBounds "
            "default_planner_request_adapters/FixStartStateCollision "
            "default_planner_request_adapters/FixStartStatePathConstraints"
        ),
        "start_state_max_bounds_error": 0.1,
    }
    ompl_pipeline.update(ompl_planning_yaml)

    pilz_planning_yaml = load_yaml("ur5_ext_control", "config/pilz_planning.yaml")
    # pilz_planning.yaml은 단일 파이프라인 형태로 작성됨 → pilz 키 아래로 들어감

    planning_pipelines_config = {
        "planning_pipelines": ["ompl", "pilz"],
        "default_planning_pipeline": "pilz",
        "ompl": ompl_pipeline,
        "pilz": pilz_planning_yaml,
    }

    # ── Trajectory execution ────────────────────────────────────────────
    controllers_yaml = load_yaml("ur_moveit_config", "config/controllers.yaml")
    moveit_controllers = {
        "moveit_simple_controller_manager": controllers_yaml,
        "moveit_controller_manager":
            "moveit_simple_controller_manager/MoveItSimpleControllerManager",
    }
    trajectory_execution = {
        "moveit_manage_controllers": False,
        "trajectory_execution.allowed_execution_duration_scaling": 1.2,
        "trajectory_execution.allowed_goal_duration_margin": 0.5,
        "trajectory_execution.allowed_start_tolerance": 0.01,
        "trajectory_execution.execution_duration_monitoring": False,
    }

    planning_scene_monitor_parameters = {
        "publish_planning_scene": True,
        "publish_geometry_updates": True,
        "publish_state_updates": True,
        "publish_transforms_updates": True,
    }

    move_group_node = Node(
        package="moveit_ros_move_group",
        executable="move_group",
        output="screen",
        parameters=[
            robot_description,
            robot_description_semantic,
            robot_description_kinematics,
            robot_description_planning,
            planning_pipelines_config,
            trajectory_execution,
            moveit_controllers,
            planning_scene_monitor_parameters,
            {"use_sim_time": use_sim_time},
        ],
    )

    rviz_config_file = PathJoinSubstitution(
        [FindPackageShare(moveit_config_package), "rviz", "view_robot.rviz"]
    )
    rviz_node = Node(
        package="rviz2",
        condition=IfCondition(launch_rviz),
        executable="rviz2",
        name="rviz2_moveit",
        output="log",
        arguments=["-d", rviz_config_file],
        parameters=[
            robot_description,
            robot_description_semantic,
            robot_description_kinematics,
            robot_description_planning,
            planning_pipelines_config,
            {"use_sim_time": use_sim_time},
        ],
    )

    return [move_group_node, rviz_node]


def generate_launch_description():
    declared = [
        DeclareLaunchArgument(
            "ur_type", default_value="ur5",
            choices=["ur3", "ur5", "ur10", "ur3e", "ur5e", "ur10e", "ur12e",
                     "ur16e", "ur20", "ur30"],
            description="UR 시리즈"),
        DeclareLaunchArgument("safety_limits", default_value="true"),
        DeclareLaunchArgument("safety_pos_margin", default_value="0.15"),
        DeclareLaunchArgument("safety_k_position", default_value="20"),
        DeclareLaunchArgument("description_package", default_value="ur_description"),
        DeclareLaunchArgument("description_file", default_value="ur.urdf.xacro"),
        DeclareLaunchArgument("moveit_config_package", default_value="ur_moveit_config"),
        DeclareLaunchArgument("moveit_config_file", default_value="ur.srdf.xacro"),
        DeclareLaunchArgument(
            "moveit_joint_limits_file",
            default_value="joint_limits_tight.yaml",
            description="ur_moveit_config 또는 ur5_ext_control/config 안의 joint_limits 파일명"),
        DeclareLaunchArgument("prefix", default_value='""'),
        DeclareLaunchArgument("use_sim_time", default_value="false"),
        DeclareLaunchArgument("launch_rviz", default_value="true"),
    ]
    return LaunchDescription(declared + [OpaqueFunction(function=launch_setup)])
