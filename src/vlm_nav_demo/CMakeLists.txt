cmake_minimum_required(VERSION 3.8)
project(vlm_nav_demo)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(vlm_nav_demo)

install(PROGRAMS
  scripts/fixture
  scripts/mock_inference
  scripts/check_ros
  DESTINATION lib/${PROJECT_NAME})
install(FILES package.xml DESTINATION share/${PROJECT_NAME})
install(FILES resource/vlm_nav_demo DESTINATION share/ament_index/resource_index/packages)

ament_package()
