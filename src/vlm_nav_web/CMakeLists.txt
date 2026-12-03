cmake_minimum_required(VERSION 3.8)
project(vlm_nav_web)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(vlm_nav_web)

install(PROGRAMS
  scripts/web_bridge
  DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY web DESTINATION share/${PROJECT_NAME})
install(FILES package.xml DESTINATION share/${PROJECT_NAME})
install(FILES resource/vlm_nav_web DESTINATION share/ament_index/resource_index/packages)

ament_package()
