cmake_minimum_required(VERSION 3.8)
project(pcl_object_detector)

if(POLICY CMP0074)
  cmake_policy(SET CMP0074 NEW)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(pcl_conversions REQUIRED)
find_package(PCL REQUIRED COMPONENTS common features filters kdtree segmentation)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(visualization_msgs REQUIRED)
find_package(voice_robot_interfaces REQUIRED)
find_package(yaml-cpp REQUIRED)

add_library(pcl_box_detector_core src/pcl_box_detector_core.cpp)
target_compile_features(pcl_box_detector_core PUBLIC cxx_std_17)
target_include_directories(
  pcl_box_detector_core
  PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
    ${PCL_INCLUDE_DIRS}
)
target_link_libraries(pcl_box_detector_core ${PCL_LIBRARIES})

add_executable(pcl_box_detector src/pcl_box_detector_node.cpp)
target_compile_features(pcl_box_detector PUBLIC cxx_std_17)
target_include_directories(pcl_box_detector PRIVATE ${PCL_INCLUDE_DIRS})
target_link_libraries(pcl_box_detector pcl_box_detector_core yaml-cpp ${PCL_LIBRARIES})
ament_target_dependencies(
  pcl_box_detector
  geometry_msgs
  pcl_conversions
  rclcpp
  sensor_msgs
  tf2_ros
  visualization_msgs
  voice_robot_interfaces
)

install(
  DIRECTORY include/
  DESTINATION include
)
install(
  TARGETS pcl_box_detector pcl_box_detector_core
  EXPORT export_pcl_box_detector_core
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME}
)
install(FILES package.xml DESTINATION share/${PROJECT_NAME})

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_pcl_box_detector_core test/test_pcl_box_detector_core.cpp)
  if(TARGET test_pcl_box_detector_core)
    target_compile_features(test_pcl_box_detector_core PUBLIC cxx_std_17)
    target_include_directories(test_pcl_box_detector_core PRIVATE ${PCL_INCLUDE_DIRS})
    target_link_libraries(test_pcl_box_detector_core pcl_box_detector_core ${PCL_LIBRARIES})
  endif()
endif()

ament_export_include_directories(include)
ament_export_targets(export_pcl_box_detector_core HAS_LIBRARY_TARGET)
ament_package()
