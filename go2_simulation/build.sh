#!/usr/bin/env bash
# go2_simulation 独立工作区构建脚本
#
# 重要：本工作区与 botbrain_ws 分离，避免包名/命名空间相互污染。
#       不要在 botbrain_ws 里也 source 这里的 install。

set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "${SCRIPT_DIR}"

if [[ ! -d /opt/ros/humble ]]; then
  echo "[ERROR] 未检测到 /opt/ros/humble。" >&2
  exit 1
fi

set +u
# shellcheck disable=SC1091
source /opt/ros/humble/setup.bash
set -u

if [[ ! -d src ]] || [[ -z "$(ls -A src 2>/dev/null)" ]]; then
  echo "[ERROR] go2_simulation/src 为空。先执行：" >&2
  echo "          git submodule update --init --recursive" >&2
  exit 1
fi

echo "==> colcon build (symlink-install)..."
colcon build --symlink-install

echo ""
echo "======================================================================="
echo "构建完成。"
echo "启动："
echo "  source ${SCRIPT_DIR}/install/setup.bash"
echo "  或直接："
echo "    bash ${SCRIPT_DIR}/run.sh              # gazebo only"
echo "    bash ${SCRIPT_DIR}/run.sh --rviz       # gazebo + rviz"
echo "    bash ${SCRIPT_DIR}/run.sh --velodyne   # 带 3D Velodyne 激光"
echo "======================================================================="
