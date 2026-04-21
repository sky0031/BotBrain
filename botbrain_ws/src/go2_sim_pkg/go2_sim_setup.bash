#!/bin/bash
# go2_sim 环境设置（被 botbrain_ws/robot_select.sh 根据 robot_model 自动 source）
#
# 对比真机 go2_pkg/go2_setup.bash：
#   - 不配 CycloneDDS、不设置静态 IP、不依赖网络接口
#   - 不 export ROS_DOMAIN_ID（让仿真和上层在同一默认域通信）
#   - 只做「告诉用户需要另外启动仿真」的提示，以及可选的 use_sim_time 环境

echo "==> [go2_sim_setup] Loaded simulation profile for Go2."
echo "    - robot_model: go2_sim"
echo "    - 真正的物理/TF/传感器由独立工作区 go2_simulation/ (Gazebo + CHAMP) 提供"
echo "    - 请在另一个终端先启动仿真："
echo "        bash go2_simulation/run.sh --rviz"
echo ""

# BotBrain 默认走 FastDDS（ROS 2 Humble 默认），不强制切 Cyclone，避免和真机 go2_setup.bash 冲突
# 如果你需要和真机一致的 Cyclone 环境，手动 source 即可。
unset CYCLONEDDS_URI 2>/dev/null || true

# 提示上层默认打开 use_sim_time
export BOTBRAIN_USE_SIM_TIME=true
