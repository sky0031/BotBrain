#!/usr/bin/env bash
# 启动 Go2 Gazebo 仿真。
#
# 用法：
#   bash run.sh                       # 默认 small_room (带墙)
#   bash run.sh --rviz                # + rviz
#   bash run.sh --world empty         # 回到 go2_config 的空 default.world
#   bash run.sh --world /path/to.world  # 传绝对路径
#   bash run.sh --velodyne            # 3D Velodyne LiDAR
#   bash run.sh --velodyne --rviz --world small_room
#
# --world 可选值：
#   small_room              → go2_sim_pkg/worlds/small_room.world（与 empty_map.pgm 几何对齐）
#   small_room_with_person  → small_room + person_standing（阶段5：YOLO 验收用）
#   empty                   → go2_config/worlds/default.world（空地）
#   <path>                  → 直接用该路径
#
# 另外开终端遥控：
#   source go2_simulation/install/setup.bash
#   ros2 run teleop_twist_keyboard teleop_twist_keyboard

set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "${SCRIPT_DIR}"

USE_RVIZ=false
USE_VELODYNE=false
WORLD_SEL="small_room"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --rviz)     USE_RVIZ=true; shift ;;
    --velodyne) USE_VELODYNE=true; shift ;;
    --world)    WORLD_SEL="$2"; shift 2 ;;
    -h|--help)
      grep '^#' "$0" | sed 's/^# \?//'
      exit 0 ;;
    *)
      echo "[ERROR] 未知参数：$1" >&2; exit 1 ;;
  esac
done

if [[ ! -f install/setup.bash ]]; then
  echo "[ERROR] 尚未构建工作区。先执行：bash build.sh" >&2
  exit 1
fi

set +u
# shellcheck disable=SC1091
source /opt/ros/humble/setup.bash
# shellcheck disable=SC1091
source install/setup.bash
set -u

LAUNCH_FILE="gazebo.launch.py"
if [[ "${USE_VELODYNE}" == "true" ]]; then
  LAUNCH_FILE="gazebo_velodyne.launch.py"
fi

RVIZ_ARG="rviz:=false"
if [[ "${USE_RVIZ}" == "true" ]]; then
  RVIZ_ARG="rviz:=true"
fi

resolve_world_path() {
  local sel="$1"
  local share_dir="${SCRIPT_DIR}/../botbrain_ws/install/go2_sim_pkg/share/go2_sim_pkg/worlds"
  local src_dir="${SCRIPT_DIR}/../botbrain_ws/src/go2_sim_pkg/worlds"
  case "${sel}" in
    small_room|small_room_with_person)
      if [[ -f "${share_dir}/${sel}.world" ]]; then
        echo "${share_dir}/${sel}.world"
      else
        echo "${src_dir}/${sel}.world"
      fi
      ;;
    empty)
      echo ""
      ;;
    /*)
      echo "${sel}"
      ;;
    *)
      echo "[ERROR] 未知 --world：${sel}" >&2
      exit 1
      ;;
  esac
}

WORLD_PATH="$(resolve_world_path "${WORLD_SEL}")"
WORLD_ARG=""
if [[ -n "${WORLD_PATH}" ]]; then
  if [[ ! -f "${WORLD_PATH}" ]]; then
    echo "[ERROR] world 文件不存在：${WORLD_PATH}" >&2
    echo "        先在 botbrain_ws 里执行 colcon build --packages-select go2_sim_pkg" >&2
    exit 1
  fi
  WORLD_ARG="world:=${WORLD_PATH}"
fi

echo "==> 启动：ros2 launch go2_config ${LAUNCH_FILE} ${RVIZ_ARG} ${WORLD_ARG}"
exec ros2 launch go2_config "${LAUNCH_FILE}" "${RVIZ_ARG}" ${WORLD_ARG}
