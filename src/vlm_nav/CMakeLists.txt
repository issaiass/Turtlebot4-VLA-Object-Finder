cmake_minimum_required(VERSION 3.8)
project(vlm_nav)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(vlm_nav)

install(PROGRAMS
  scripts/navigator
  scripts/agent_bridge
  scripts/base_watchdog
  scripts/ekf_inputs
  scripts/tag_localizer
  scripts/camera_check
  DESTINATION lib/${PROJECT_NAME})
install(FILES package.xml DESTINATION share/${PROJECT_NAME})
install(FILES resource/vlm_nav DESTINATION share/ament_index/resource_index/packages)

ament_package()
