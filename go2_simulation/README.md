# Go2 Simulation（阶段 1：仿真本体）

> 本目录对应 `learn_doc/go2_sim_接入计划.md` 的 **阶段 1**：在宿主机跑通 Gazebo Classic + CHAMP + Go2，**不接 BotBrain**。
>
> 阶段 2 及之后的适配包（`go2_sim_pkg`）会放在 `botbrain_ws/src/` 下，与本目录分开。

## 目录说明

```
go2_simulation/
├── README.md                 # 本文件：阶段 1 启动说明
├── README_legacy_mock.md     # 旧的 mock 适配器思路（历史存档，勿用）
├── .gitignore                # 忽略 build/install/log
├── install_deps.sh           # 一键安装 Gazebo Classic + ros-humble-* 依赖
├── build.sh                  # 独立工作区 colcon build
├── run.sh                    # 启动 Gazebo 仿真
└── src/
    └── unitree-go2-ros2/     # [submodule] anujjain-dev/unitree-go2-ros2 @ humble
                              #   该仓库是**自包含**的，内嵌了：
                              #     - champ 全家桶 (champ/champ_base/champ_bringup/
                              #       champ_config/champ_description/champ_gazebo/
                              #       champ_msgs/champ_navigation)
                              #     - champ_teleop
                              #     - go2_config / go2_description
                              #   因此不需要再挂 chvmp/champ 和 chvmp/champ_teleop，
                              #   否则会出现包名重复导致 colcon 冲突。
```

**重要**：本工作区**独立**于 `botbrain_ws/`，不要把它放进 `botbrain_ws/src/`，也不要同时 source 两者的 `install/setup.bash`。

---

## 首次启动流程（新机器）

### 1) 安装系统依赖（需要 sudo）

```bash
bash go2_simulation/install_deps.sh
```

会安装：
- Gazebo Classic 11 + `gazebo_ros_pkgs` + `gazebo_ros2_control`
- `ros2_control` / `ros2_controllers` / `xacro` / `robot_localization`
- Velodyne 相关（3D 激光 launch 用）
- `nav2` / `rviz2` / `teleop_twist_keyboard` / `slam_toolbox`
- `colcon` / `rosdep` / `vcstool`

### 2) 拉取子模块

```bash
cd /home/yl/codes/github/BotBrain
git submodule update --init --recursive
```

Submodule 列表：

| 路径 | 仓库 | 分支 |
|---|---|---|
| `go2_simulation/src/unitree-go2-ros2` | `anujjain-dev/unitree-go2-ros2` | `humble` |

该仓库已内嵌 CHAMP 全家桶（`champ*`）和 `champ_teleop`，是 fork 过的 Go2 专用版本，因此 **不需要** 单独挂 `chvmp/champ` 和 `chvmp/champ_teleop`。

构建后会生成的 ROS 包（共 11 个）：
`champ`、`champ_base`、`champ_bringup`、`champ_config`、`champ_description`、`champ_gazebo`、`champ_msgs`、`champ_navigation`、`champ_teleop`、`go2_config`、`go2_description`。

### 3) 构建

```bash
bash go2_simulation/build.sh
```

### 4) 启动 Gazebo + CHAMP

终端 A：
```bash
bash go2_simulation/run.sh --rviz
```

终端 B（遥控）：
```bash
source /home/yl/codes/github/BotBrain/go2_simulation/install/setup.bash
ros2 run teleop_twist_keyboard teleop_twist_keyboard
```

---

## 阶段 1 验收清单

对应 `learn_doc/go2_sim_接入计划.md` §5 阶段 1：

- [ ] `run.sh --rviz` 启动后，Gazebo 里 Go2 站立，RViz 不报 TF 错误
- [ ] `ros2 topic list` 能看到：
  - `/cmd_vel`
  - `/odom` 或 `/odom/ground_truth`
  - `/imu/data`
  - `/joint_states`
  - `/scan` 或 `/velodyne_points`（取决于是否 `--velodyne`）
  - `/tf`、`/tf_static`
- [ ] 用 `teleop_twist_keyboard` 发 `cmd_vel`，Gazebo 里的狗能前后左右走
- [ ] `ros2 run tf2_tools view_frames`：完整 TF 树（`odom → base_footprint → base_link → ...`）

全部通过后，就可以进入阶段 2：在 `botbrain_ws/src/` 下新建 `go2_sim_pkg`，做话题/服务契约对齐。

---

## 常见问题

### Gazebo 启动很慢或卡在"Preparing your Gazebo world..."
首次启动会下载 Gazebo 模型库，可能需要几分钟。后续会命中本地缓存。  
如果长时间卡住，可以：
```bash
export GAZEBO_MODEL_DATABASE_URI=""   # 跳过模型库下载
```

### `gazebo_ros2_control` 找不到
```bash
sudo apt install ros-humble-gazebo-ros2-control
```

### CHAMP 编译报某个头文件找不到
通常是 submodule 没拉全。重跑：
```bash
git submodule update --init --recursive
```

### 机器人抖动 / 倒地
CHAMP 的 Go2 步态参数在 `src/unitree-go2-ros2/go2_config/gait/gait.yaml`。  
首次可以保持默认，能走路即算过关；调参留到阶段 2 之后再做。

### 想切换 2D Hokuyo 激光 vs 3D Velodyne
`src/unitree-go2-ros2/robots/description/go2_description/xacro/robot_VLP.xacro` 里有注释掉的两段，按需切换。

---

## 为什么独立一个工作区而不是放进 `botbrain_ws/src/`？

1. CHAMP / unitree-go2-ros2 都是**第三方源码**，用 submodule 管理版本；塞进 `botbrain_ws` 会让主仓库变复杂
2. 避免 colcon 构建两边打架（CHAMP 的依赖树很大）
3. 阶段 2 的 `go2_sim_pkg`（薄适配层）**才是**放进 `botbrain_ws/src/` 的东西，它通过 ROS topic/service **运行时**连到本工作区起来的 Gazebo，两边在构建期完全解耦

参考 `learn_doc/go2_sim_接入计划.md` §4 仓库与目录规划。
