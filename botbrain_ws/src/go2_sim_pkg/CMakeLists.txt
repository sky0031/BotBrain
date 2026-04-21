cmake_minimum_required(VERSION 3.8)
project(go2_sim_pkg)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)
find_package(rclpy REQUIRED)

# Share resources (URDF / launch / config) so bot_bringup + bot_description
# can locate them via get_package_share_directory().
install(
  DIRECTORY
    launch
    xacro
    config
    worlds
  DESTINATION
    share/${PROJECT_NAME}/
)

# Python executables (stub services, etc.)
install(PROGRAMS
  scripts/go2_sim_stub_services.py
  scripts/go2_sim_stub_mapping.py
  scripts/sim_cmd_vel_odom.py
  scripts/scan_filter.py
  DESTINATION lib/${PROJECT_NAME}
)

ament_python_install_package(${PROJECT_NAME})

ament_package()
