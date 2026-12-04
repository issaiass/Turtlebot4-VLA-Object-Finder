cmake_minimum_required(VERSION 3.8)
project(vlm_nav_costmap)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
endif()
if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic -Wconversion -Werror)
endif()

find_package(ament_cmake REQUIRED)
find_package(nav2_costmap_2d REQUIRED)
find_package(nav2_util REQUIRED)
find_package(pluginlib REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(tf2 REQUIRED)
find_package(tf2_ros REQUIRED)

# The core has no ROS dependency, so its rules are tested on plain rendered images.
add_library(depth_projection SHARED src/depth_projection.cpp)
target_include_directories(depth_projection PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include/${PROJECT_NAME}>)

# The Nav2 costmap plugin around the core.
add_library(depth_obstacle_layer SHARED src/depth_obstacle_layer.cpp)
target_link_libraries(depth_obstacle_layer PUBLIC depth_projection)
set(layer_dependencies nav2_costmap_2d nav2_util pluginlib rclcpp sensor_msgs tf2 tf2_ros)
ament_target_dependencies(depth_obstacle_layer SYSTEM PUBLIC ${layer_dependencies})
pluginlib_export_plugin_description_file(nav2_costmap_2d costmap_plugins.xml)

install(DIRECTORY include/ DESTINATION include/${PROJECT_NAME})
install(TARGETS depth_projection depth_obstacle_layer EXPORT export_${PROJECT_NAME}
  ARCHIVE DESTINATION lib LIBRARY DESTINATION lib RUNTIME DESTINATION bin)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_depth_projection test/test_depth_projection.cpp)
  target_link_libraries(test_depth_projection depth_projection)
  # Loads the plugin by name, so it needs the package index of the installed tree.
  ament_add_gtest(test_depth_obstacle_layer test/test_depth_obstacle_layer.cpp
    APPEND_ENV AMENT_PREFIX_PATH=${CMAKE_INSTALL_PREFIX} LD_LIBRARY_PATH=${CMAKE_INSTALL_PREFIX}/lib)
  if(TARGET test_depth_obstacle_layer)
    target_link_libraries(test_depth_obstacle_layer depth_projection)
    ament_target_dependencies(test_depth_obstacle_layer SYSTEM ${layer_dependencies} geometry_msgs)
    add_dependencies(test_depth_obstacle_layer depth_obstacle_layer)
  endif()
endif()

ament_export_targets(export_${PROJECT_NAME} HAS_LIBRARY_TARGET)
ament_export_dependencies(${layer_dependencies})
ament_package()
