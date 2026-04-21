# Go2 仿真启动手册

> 日常启动各个节点的速查表。第一次读完一遍就够了，之后照抄命令即可。
> 详细原理见 `learn_doc/go2_sim_接入计划.md`。

sudo pkill -9 -f "ros2|gazebo|gzserver|gzclient|rviz|robot_state_publisher|controller_manager|champ|rtab"

## 0. 准备（每次开机一次即可）

```bash
# 1) 切配置到仿真
cd /home/yl/codes/github/BotBrain
cp botbrain_ws/robot_config.go2_sim.example.yaml botbrain_ws/robot_config.yaml

# 2) 构建仿真工作区（只在改过 go2_simulation/ 的源码后才需要重跑）
cd go2_simulation
colcon build --symlink-install
source install/setup.bash    # 本步仅用于 A 终端；不要污染 BotBrain 终端

# 3) 构建 BotBrain 工作区
cd /home/yl/codes/github/BotBrain/botbrain_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-skip g1_pkg
source install/setup.bash
```

### 0.1 系统级 ROS 依赖（装一次就够）

```bash
# RTAB-Map（阶段 6 建图）
sudo apt install -y ros-humble-rtabmap-ros

# Nav2（阶段 3/4 导航 + 定位，一般装 ROS 时已带，没有再补）
sudo apt install -y ros-humble-navigation2 ros-humble-nav2-bringup

# rosbridge（阶段 2 前端桥接）
sudo apt install -y ros-humble-rosbridge-server
```

验证：

```bash
ros2 pkg list | grep -E 'rtabmap_slam|nav2_amcl|rosbridge_server'
```

> **两个工作区别混 source**：A 终端只 source `go2_simulation/install/setup.bash`；B/C/D 终端只 source `botbrain_ws/install/setup.bash`。它们通过 ROS topic 在运行时对话，不需要共用 PYTHONPATH。

---

## 1. 终端角色总览


| 终端    | 作用                                                    | 什么时候开                  |
| ----- | ----------------------------------------------------- | ---------------------- |
| **A** | Gazebo 仿真（物理 + 传感器 + CHAMP 控制器）                       | 永远要开                   |
| **B** | BotBrain bringup（twist_mux + Nav2 + rosbridge + 前端桥接） | 永远要开                   |
| **C** | RTAB-Map SLAM（建图 / 定位）                                | 想在前端 Maps 页建图 / 加载地图时开 |
| **D** | YOLO（物体检测）                                            | 有 NVIDIA 显卡 + 想跑检测时开   |
| **E** | 前端 Web（3000 端口）                                       | 想从浏览器操作时开              |


---

## 2. 终端 A：Gazebo 仿真

```bash
cd /home/yl/codes/github/BotBrain/go2_simulation
source install/setup.bash
bash run.sh --rviz                              # 默认 small_room.world（带墙小房间）
```

其他世界：

```bash
bash run.sh --rviz --world empty                     # 空地（CHAMP 上游默认）
bash run.sh --rviz --world small_room_with_person    # 带"人"box（给 YOLO 验证用）
```

不开 Rviz 省资源：去掉 `--rviz` 即可。

**启动完成的标志**：Gazebo 窗口出现机器狗、终端日志不再刷 `waiting for service /controller_manager`、`ros2 topic hz /scan` 稳定在 ~15 Hz。

---

## 3. 终端 B：BotBrain bringup

**默认模式（AMCL 静态地图定位，日常遥控 / Nav2 导航）**：

```bash
cd /home/yl/codes/github/BotBrain/botbrain_ws
source install/setup.bash
ros2 launch bot_bringup bringup.launch.py
```

**RTAB-Map 建图模式**（要同步在 C 终端起 rtabmap）：

```bash
cd /home/yl/codes/github/BotBrain/botbrain_ws
source install/setup.bash
BOTBRAIN_RTABMAP=1 ros2 launch bot_bringup bringup.launch.py
```

两个模式的区别：


| 组件                                                | 默认  | `BOTBRAIN_RTABMAP=1`       |
| ------------------------------------------------- | --- | -------------------------- |
| `go2_sim_stub_mapping`（Maps 页 stub）               | 起   | **不起**（让真 rtab_manager 接管） |
| `amcl` + `map_server`                             | 起   | **不起**（rtabmap 发 map→odom） |
| `controller_server` / `planner_server` / Nav2 全家桶 | 起   | 起                          |
| `twist_mux` / `rosbridge` / `joystick_bot`        | 起   | 起                          |


**启动完成的标志**：日志刷到 `Creating bond timer...` 就停了、`ros2 lifecycle list` 里 Nav2 节点全是 `active`。

---

## 4. 终端 C：RTAB-Map（建图 / 定位）

**前提**：终端 B 一定要用 `BOTBRAIN_RTABMAP=1` 启动，否则会出现两个 `map→odom` 发布者打架。

```bash
cd /home/yl/codes/github/BotBrain/botbrain_ws
source install/setup.bash
ros2 launch go2_sim_pkg rtabmap.launch.py                    # 默认 mapping 模式
```

其他场景：

```bash
# 定位模式（只匹配、不扩图）
ros2 launch go2_sim_pkg rtabmap.launch.py mode:=localization

# 指定地图文件
ros2 launch go2_sim_pkg rtabmap.launch.py database_path:=/abs/path/room1.db
```

地图存哪：`botbrain_ws/src/go2_sim_pkg/maps/*.db`（rtab_manager 自动扫这个目录）。

**启动完成的标志**：日志出现 `rtab_manager inactive; activating.` + `Services are UP.`（约 10 s）。然后 `ros2 lifecycle get /rtab_manager` 返回 `active`。

---

## 5. 终端 D：YOLO 物体检测（仅 NVIDIA GPU 机器）

```bash
cd /home/yl/codes/github/BotBrain/botbrain_ws
source install/setup.bash
ros2 launch go2_sim_pkg yolo.launch.py
```

指定权重：

```bash
ros2 launch go2_sim_pkg yolo.launch.py \
  pt_path:=$HOME/.cache/ultralytics/yolo11n.pt \
  engine_path:=$HOME/.cache/ultralytics/yolo11n.engine
```

> 本机是 AMD GPU 的话别启，`on_configure` 会在 CUDA/TensorRT 初始化时挂掉。属已知限制，不影响其他模块。

---

## 6. 终端 E：前端 Web

```bash
cd /home/yl/codes/github/BotBrain/frontend
npm run dev:oss
```

浏览器打开 `http://localhost:3000`，默认免登录。前端通过 `ws://localhost:9090`（rosbridge）连到 BotBrain。

---

## 7. 常见组合

### 组合 1：日常遥控 + Nav2 导航

```
终端 A: bash run.sh --rviz
终端 B: ros2 launch bot_bringup bringup.launch.py
终端 E: npm run dev:oss
```

操作：前端 Robot Controls 摇杆遥控 / Rviz 点 "2D Nav Goal" 发目标。

### 组合 2：RTAB-Map 建图

```
终端 A: bash run.sh --rviz
终端 B: BOTBRAIN_RTABMAP=1 ros2 launch bot_bringup bringup.launch.py
终端 C: ros2 launch go2_sim_pkg rtabmap.launch.py
终端 E: npm run dev:oss
```

操作：前端 Maps 页 New → 填文件名 → 遥控狗跑一圈 → Save。

### 组合 3：完整（建图 + YOLO，需 N 卡）

```
终端 A: bash run.sh --rviz --world small_room_with_person
终端 B: BOTBRAIN_RTABMAP=1 ros2 launch bot_bringup bringup.launch.py
终端 C: ros2 launch go2_sim_pkg rtabmap.launch.py
终端 D: ros2 launch go2_sim_pkg yolo.launch.py
终端 E: npm run dev:oss
```

---

## 8. 关停

每个终端 `Ctrl-C` 一次即可，顺序从后往前（E → D → C → B → A）更干净。

**Ctrl-C 卡住**（很常见，主要是 Nav2 `lifecycle_manager` 关停死锁 + Python 节点 `rcl_shutdown already called` 循环导致 launch runtime 等不到干净退出）：

打开**一个新终端**，按顺序执行：

```bash
# 1) Gazebo 侧
pkill -9 -f 'gzserver|gzclient|spawn_entity'

# 2) BotBrain bringup（终端 B）
pkill -9 -f 'ros2 launch bot_bringup'
pkill -9 -f 'lifecycle_manager'
pkill -9 -f 'controller_server|planner_server|smoother_server|behavior_server|bt_navigator|waypoint_follower'
pkill -9 -f 'twist_mux|rosbridge_websocket|rosapi_node'
pkill -9 -f 'robot_state_publisher|static_transform_publisher'
pkill -9 -f 'js_node.py|nav2_utils.py|go2_sim_stub_services.py|zero_vel_publisher.py'

# 3) RTAB-Map（终端 C）
pkill -9 -f 'rtabmap|rtab_manager'

# 4) YOLO（终端 D，如果起过）
pkill -9 -f 'yolo_node'

# 5) 确认清干净
ps -ef | grep -E 'ros2|nav2|gazebo|rtabmap|yolo' | grep -v grep
```

偷懒一把梭（只有这台机器只跑 BotBrain 时可用）：

```bash
pkill -9 -f 'botbrain_ws|go2_simulation|ros2 launch|gzserver|gzclient'
```

---

## 9. 快速自检命令

```bash
# TF 树连通性
ros2 run tf2_tools view_frames                  # 生成 frames.pdf

# 话题健康度
ros2 topic hz /scan                             # 应 ~15 Hz
ros2 topic hz /odom                             # 应 ~50 Hz（CHAMP 默认）
ros2 topic hz /front_camera/color/image_raw     # 应 ~15 Hz

# 生命周期节点状态
ros2 lifecycle list                             # Nav2 / rtab_manager / yolo_node 都应 active

# map→odom 到底谁发的
ros2 run tf2_ros tf2_echo map odom              # 看 "frame_id"，amcl 或 rtabmap 二选一
```

---

## 10. 碰到问题优先看

- `learn_doc/go2_sim_接入计划.md`：完整架构 + 每阶段踩坑记录
- `botbrain_ws/src/go2_sim_pkg/README.md`：`go2_sim_pkg` 详细设计 + 每阶段验收清单

