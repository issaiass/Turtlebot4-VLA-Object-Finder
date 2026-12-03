cmake_minimum_required(VERSION 3.8)
project(vlm_nav_bringup)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

ament_python_install_package(vlm_nav_bringup)

install(DIRECTORY launch DESTINATION share/${PROJECT_NAME})
install(DIRECTORY config DESTINATION share/${PROJECT_NAME})
install(FILES package.xml DESTINATION share/${PROJECT_NAME})
install(FILES resource/vlm_nav_bringup DESTINATION share/ament_index/resource_index/packages)

ament_package()
