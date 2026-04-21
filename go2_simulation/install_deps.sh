#!/usr/bin/env bash
# go2_simulation 依赖安装脚本
#
# 作用：
#   安装 anujjain-dev/unitree-go2-ros2（内嵌 CHAMP）运行所需的
#   ROS 2 Humble、Gazebo Classic 11、以及一系列 ros-humble-* 包。
#
# 使用：
#   bash go2_simulation/install_deps.sh
#
# 前置：
#   - Ubuntu 22.04
#   - /opt/ros/humble 已安装（ROS 2 Humble Desktop 建议）
#
# 注意：
#   - 需要 sudo 权限（apt install）
#   - 本脚本不会动 botbrain_ws，安装的是**系统级**依赖

set -euo pipefail

if [[ ! -d /opt/ros/humble ]]; then
  echo "[ERROR] 未检测到 /opt/ros/humble，请先安装 ROS 2 Humble Desktop。" >&2
  echo "        参考：https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debians.html" >&2
  exit 1
fi

# ROS 的 setup.bash 会展开若干「可选」环境变量；在 set -u 下会报 unbound variable
set +u
# shellcheck disable=SC1091
source /opt/ros/humble/setup.bash
set -u

echo "==> 更新 apt 索引..."
sudo apt update

echo "==> 安装 Gazebo Classic 11 及桥接..."
# Ubuntu 22.04 默认 apt 源里的 gazebo 就是 Classic 11
sudo apt install -y \
  gazebo \
  ros-humble-gazebo-ros \
  ros-humble-gazebo-ros-pkgs \
  ros-humble-gazebo-plugins \
  ros-humble-gazebo-ros2-control

echo "==> 安装 ros2_control / ros2_controllers / xacro / robot_localization..."
sudo apt install -y \
  ros-humble-xacro \
  ros-humble-robot-localization \
  ros-humble-ros2-controllers \
  ros-humble-ros2-control \
  ros-humble-joint-state-publisher \
  ros-humble-joint-state-publisher-gui \
  ros-humble-robot-state-publisher

echo "==> 安装 Velodyne 相关（anujjain-dev 的 velodyne launch 用得到）..."
sudo apt install -y \
  ros-humble-velodyne \
  ros-humble-velodyne-gazebo-plugins \
  ros-humble-velodyne-description \
  ros-humble-velodyne-pointcloud \
  ros-humble-velodyne-laserscan

echo "==> 安装 Nav2 / RViz / teleop（调试用）..."
sudo apt install -y \
  ros-humble-rviz2 \
  ros-humble-teleop-twist-keyboard \
  ros-humble-navigation2 \
  ros-humble-nav2-bringup \
  ros-humble-slam-toolbox

echo "==> 安装 BotBrain bringup 依赖的系统级 ROS 包..."
# bot_bringup/launch/bringup.launch.py 会 include:
#   - rosbridge_server (ros-humble-rosbridge-suite): WebSocket 前端通信
#   - twist_mux        (ros-humble-twist-mux):       cmd_vel 多路仲裁
# go2_sim_pkg/launch/robot_interface.launch.py 会用:
#   - topic_tools relay (ros-humble-topic-tools):    cmd_vel_out -> /cmd_vel
sudo apt install -y \
  ros-humble-rosbridge-suite \
  ros-humble-twist-mux \
  ros-humble-topic-tools

echo "==> 安装 colcon / rosdep 工具链..."
sudo apt install -y \
  python3-colcon-common-extensions \
  python3-rosdep \
  python3-vcstool

echo "==> 初始化/更新 rosdep..."
if [[ ! -f /etc/ros/rosdep/sources.list.d/20-default.list ]]; then
  sudo rosdep init || true
fi
rosdep update

# 对 src/ 下的子仓库跑 rosdep install（如果 submodule 已经拉下来了）
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
if [[ -d "${SCRIPT_DIR}/src" ]] && [[ -n "$(ls -A "${SCRIPT_DIR}/src" 2>/dev/null)" ]]; then
  echo "==> 对 go2_simulation/src 执行 rosdep install..."
  cd "${SCRIPT_DIR}"
  rosdep install --from-paths src --ignore-src -r -y || {
    echo "[WARN] rosdep install 有失败条目，检查输出；通常是第三方包名未注册，可忽略后继续手动处理。"
  }
fi

echo ""
echo "======================================================================="
echo "依赖安装完成。"
echo "下一步："
echo "  1) 确认已拉 submodule：    git submodule update --init --recursive"
echo "  2) 构建仿真工作区：        bash go2_simulation/build.sh"
echo "  3) 启动 Gazebo 仿真：      bash go2_simulation/run.sh"
echo "======================================================================="
