cmake_minimum_required(VERSION 3.8)
project(voice_robot_interfaces)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(action_msgs REQUIRED)

set(msg_files
  "msg/Utterance.msg"
  "msg/RobotState.msg"
  "msg/SubjobStep.msg"
  "msg/VisionPickPose.msg"
  "msg/VisionPickPoseArray.msg"
  "msg/ConversationMessage.msg"
)

set(srv_files
  "srv/MoveToWaypoint.srv"
  "srv/JogPose.srv"
  "srv/SetGripper.srv"
  "srv/SaveWaypoint.srv"
  "srv/SaveWaypointFromJoints.srv"
  "srv/ListWaypoints.srv"
  "srv/SetFreedrive.srv"
  "srv/Confirm.srv"
  "srv/EmergencyStop.srv"
  "srv/RunProgram.srv"
  "srv/SaveProgram.srv"
  "srv/ListPrograms.srv"
  "srv/ComposeProgram.srv"
  "srv/CorrectGraspWithVision.srv"
  "srv/SelectVisionPickPose.srv"
)

set(action_files
  "action/RunScenario.action"
  "action/ListenForCommand.action"
  "action/MoveToPose.action"
)

rosidl_generate_interfaces(${PROJECT_NAME}
  ${msg_files}
  ${srv_files}
  ${action_files}
  DEPENDENCIES builtin_interfaces geometry_msgs std_msgs action_msgs
)

ament_export_dependencies(rosidl_default_runtime)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()
endif()

ament_package()
