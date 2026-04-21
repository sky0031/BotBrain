# Go2 仿真接入 BotBrain 计划文档

> 目标：在 BotBrain 体系中为宇树 Go2 增加**仿真能力**。仿真侧只负责 *物理 / 传感器 / 被控对象*；导航、定位、YOLO 等继续复用 `bot_navigation` / `bot_localization` / `bot_yolo`，不在仿真仓库里再实现一套。

---

## 1. 背景与选型

| 维度 | 选择 | 说明 |
|---|---|---|
| ROS 版本 | ROS 2 Humble (Ubuntu 22.04) | 与 BotBrain 主线一致 |
| 仿真器 | Gazebo Classic 11（第一阶段）| 与 `anujjain-dev/unitree-go2-ros2` 原仓库保持一致；`ros_gz (Fortress)` 作为后续可选 |
| 仿真底座 | `anujjain-dev/unitree-go2-ros2` (humble 分支, CHAMP + Gazebo) | 不依赖其自带 Nav2/SLAM（README 本身也说未完成）|
| 导航形态 | Nav2 + 2D 栅格 | 仿真侧 2D 激光 + 可选 RGB-D |
| 运行位置 | 先宿主机跑通，Docker 后置 | 避免 X11/GPU/CHAMP 三重叠加风险 |

**不作为当前主线**：`robocup_g1` / `catkin_ws`（ROS1 Noetic）、双足 G1、Isaac、ROS2-Gazebo-GO2 等。

---

## 2. 架构契约（为什么可以"无侵入"接入）

BotBrain 的 `bot_bringup` 只对"一台机器人"要求以下几件事，这是仿真能以适配包形式接入的根本原因：

- 包名 `{robot_model}_pkg`
- 入口 `launch/robot_interface.launch.py`
- 描述 `xacro/robot.xacro`（或 `urdf/robot.urdf`，由 `description_file_type` 决定）
- 可选 `{robot_model}_setup.bash`（被 `botbrain_ws/robot_select.sh` source）

对应代码位置：

- `botbrain_ws/src/bot_bringup/launch/bringup.launch.py` 按 `robot_model` 动态 include
- `botbrain_ws/robot_select.sh` 按 `robot_model` source setup
- `botbrain_ws/src/bot_description/launch/robot_description.launch.py` 按 `robot_model` 读 URDF

**结论**：只需产出一个 `go2_sim_pkg`，`robot_config.yaml` 里把 `robot_model` 改成 `go2_sim`，上层一切（twist_mux / nav / rosa / rosbridge / 前端）都无需改动。

---

## 3. 话题 / 服务契约（从 `go2_pkg` 反推）

`go2_sim_pkg` 必须对齐的接口（所有节点置于 `namespace=robot_name` 下，TF 前缀 `{robot_name}/`）：

### 3.1 订阅（上层 → 机器人）

| 话题 | 类型 | 来源 |
|---|---|---|
| `cmd_vel_out` | `geometry_msgs/Twist` | `twist_mux` 的输出，机器人唯一的运动指令入口 |

### 3.2 发布（机器人 → 上层）

| 话题 | 类型 | 用途 |
|---|---|---|
| `odom` | `nav_msgs/Odometry` | Nav2 / 定位 |
| `imu/data` | `sensor_msgs/Imu` | EKF / 定位 |
| `joint_states` | `sensor_msgs/JointState` | TF / 可视化 |
| `pointcloud` | `sensor_msgs/PointCloud2` | 可选（3D 激光） |
| `scan` | `sensor_msgs/LaserScan` | Nav2 2D 代价图 |
| `battery` / `imu_temp` / `robot_status` | 对应自定义或标准类型 | 状态上报（可 stub）|
| TF：`map → odom → {robot_name}/base → ...` | — | 整棵 TF 树 |

### 3.3 服务（真机 `go2_write.py` 暴露的一整套）

- `mode`、`pose`、`body_height`、`continuous_gait`、`euler`、`foot_raise_height`
- `switch_gait`、`switch_joystick`、`speed_level`、`current_mode`
- `emergency_stop`、`light_control`、`obstacle_avoidance`

> 仿真侧没有对应 Sport API，但 `bot_rosa` / `bot_state_machine` / 前端可能调用。
> **策略**：`go2_sim_pkg` 里写一个 stub 服务节点，全部返回 `success=true` + 打日志；避免上层调用挂掉。

---

## 4. 仓库与目录规划

```
BotBrain/
├── botbrain_ws/
│   └── src/
│       ├── go2_pkg/              # 现有：真机
│       └── go2_sim_pkg/          # 【新增】薄适配层
│           ├── launch/
│           │   └── robot_interface.launch.py   # 仿真入口 + remap + stub
│           ├── xacro/
│           │   └── robot.xacro                 # 带 Gazebo 插件的 sim URDF
│           ├── config/
│           │   ├── nav2_params_sim.yaml        # use_sim_time:true 等覆盖
│           │   └── ros2_control.yaml           # 若用 ros2_control
│           ├── scripts/
│           │   └── go2_sim_stub_services.py    # stub 服务节点
│           ├── go2_sim_setup.bash
│           ├── CMakeLists.txt
│           └── package.xml
│
└── go2_simulation/               # 【新增】仿真本体（submodule 或 vendor）
    └── unitree-go2-ros2/         # anujjain-dev/unitree-go2-ros2 humble
```

**要点**：
- 仿真本体**不放进** `botbrain_ws/src/`，避免 colcon 污染和第三方依赖与 BotBrain 打架
- `go2_sim_pkg` 只写 launch / remap / stub，**不复刻物理逻辑**

---

## 5. 分阶段落地计划

### 阶段 0：架构准备（0.5 天）

| 任务 | 产出 | 验收 |
|---|---|---|
| 新建 `go2_simulation/` 目录，vendor 或 submodule 引入 anujjain-dev 仓库 | 目录存在，能独立 `colcon build` | 构建无错 |
| 新建 `botbrain_ws/src/go2_sim_pkg/` 空壳（`package.xml` + 空 launch + 空 xacro）| 包可被 colcon 识别 | `ros2 pkg list \| grep go2_sim_pkg` |
| `robot_config.yaml` 支持 `robot_model: go2_sim`（空跑）| 切过去 `bringup.launch.py` 能起来但不执行实体动作 | 不报错退出 |

### 阶段 1：仿真本体跑通（不接 BotBrain，1–2 天）

| 任务 | 产出 | 验收 |
|---|---|---|
| 在宿主机按 anujjain-dev README 跑通 Gazebo + CHAMP + Go2 | Gazebo 启动，狗站立 | `rostopic list` 看到 `/cmd_vel`、`/joint_states`、`/odom` 等 |
| 用 `teleop_twist_keyboard` 遥控 | 仿真狗前后左右走 | Gazebo 内可见位移 |
| TF 树检查 | `ros2 run tf2_tools view_frames` 完整 | `map/odom/base_link/...` 都在 |

> 本阶段**不涉及 BotBrain**，只是把仿真器本身调通。

### 阶段 2：桥接到 BotBrain（关键阶段，2–3 天） ✅ 初版实现已落地

这是整条路的**核心里程碑**。跑通后面阶段都只是"再多挂点东西"。

> **实施策略调整**（基于阶段 1 实测 TF 命名）：
> - 阶段 1 实测仿真默认 frame 是 `odom/base_footprint/base_link/trunk/...`（**无前缀**）。为避免阶段 2 同时做"命名空间对齐"和"协议对齐"两件难事，**初版把 `robot_name` 留空**，让 BotBrain 在根命名空间下跑，零 remap 就能对齐仿真。
> - `go2_sim_pkg/xacro/robot.xacro` 采用**最小 dummy URDF** 策略（含 `interface_link` 占位），不重复发布 Go2 描述。真正的 Go2 描述由仿真器自己的 `robot_state_publisher` 发布。两棵独立 TF 树共存。
> - 阶段 2 不做 `use_sim_time` 全链路传递——留给阶段 3 Nav2。当前 BotBrain 各节点用墙钟、仿真用 sim_clock，因 frame 名不相交不会触发 TF extrapolation 错误。

#### 2.1 dummy `xacro/robot.xacro` ✅
- 只声明两个 frame：`sim_dummy_base`（根）、`interface_link`（给 `bot_description` 的静态 TF 用）
- 不引入真实 Go2 几何 / mesh——避免和仿真器 TF 冲突

#### 2.2 `launch/robot_interface.launch.py` ✅
职责精简为两件事（比原计划减少两项）：

1. **Topic relay**：`/{ns}/cmd_vel_out` → `/cmd_vel`（用 `topic_tools/relay`）
2. **启动 stub 服务节点** `go2_sim_stub_services.py`

**不做**：
- 不启动仿真（用户 `bash go2_simulation/run.sh --rviz` 另起终端）
- 不 remap `odom/imu/scan/joint_states`（`robot_name=""` 时自然对齐，无需 remap）
- 不强制 `use_sim_time`（阶段 3 Nav2 时再统一处理）

#### 2.3 `scripts/go2_sim_stub_services.py` ✅
- 覆盖 `go2_pkg/go2_write.py` 里**完整 13 个** Sport-mode 服务
- 每个返回 `success=True` + 打印 `[stub] <srv> (params...)`
- 保留 `current_mode` 小状态（记住上次 `mode()` 调用），体现 stub 也能有最低限度语义

#### 2.4 `go2_sim_setup.bash` ✅
- **不** 设 `RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`（避免和仿真器默认 FastDDS 冲突）
- **不** 做 IP 配置（仿真里无真机网络）
- 打印 profile 提示信息，提醒用户另开终端启动仿真
- `export BOTBRAIN_USE_SIM_TIME=true`（阶段 3 会用到）

#### 2.5 配置模板 ✅
- `botbrain_ws/robot_config.go2_sim.example.yaml`：阶段 2 推荐配置模板

#### 2.6 验收
- `robot_config.yaml` 里 `robot_model: go2_sim`、`robot_name: ""`
- 终端 A：`bash go2_simulation/run.sh --rviz`
- 终端 B：`colcon build --symlink-install --packages-skip g1_pkg && ros2 launch bot_bringup bringup.launch.py`
  > 若本机没装 Unitree `unitree_sdk2`（Go2 仿真用不上），必须 skip 掉 `g1_pkg`；否则它的失败会让 colcon 把 `bot_bringup` 等并行未完成包一并 abort。
- **验收点**（详见 `botbrain_ws/src/go2_sim_pkg/README.md` 阶段 2 验收清单）：
  - 手柄 / 网页前端发 `cmd_vel`，`/cmd_vel_out` 有消息，仿真狗会走
  - `ros2 service list` 里 13 个 Sport-mode 服务齐全
  - 任意 stub 服务调用返回 `success=True`
  - rosbridge WebSocket 启动成功
  - `view_frames` 呈现两棵独立子树（仿真主干 + dummy）——**预期现象**

#### 2.7 前端离线免登录模式 ✅

为了让用户不必搭 Supabase 项目也能打开网页控制仿真狗，我们给前端加了一个开关：

- 新增 `frontend/src/utils/offline-mode.ts`：环境变量 `NEXT_PUBLIC_BOTBRAIN_OFFLINE=1` 启用
- 新增 `frontend/src/utils/supabase-noop-client.ts`：用 Proxy 实现的全链式 no-op 客户端
  - `.auth.getSession()` / `.auth.getUser()` 返回内置 guest user
  - `.from(...).select/.insert/.update/.delete/.eq/.order/...` 返回 `{ data: [], error: null }`
  - `.storage.from().upload/.getPublicUrl()`、`.channel().on().subscribe()` 全部 noop
- `middleware.ts` 离线模式短路放行
- `app/page.tsx` 离线模式直接 `router.replace('/dashboard')`，不 flash 登录页
- `SupabaseProvider.signOut` 离线模式 noop
- 模板：`frontend/.env.example`

**启动方式**：

```bash
cp frontend/.env.example frontend/.env.local
cd frontend && npm install && npm run dev:oss
# 打开 http://localhost:3000 → 自动进 dashboard
# 连接设置里把 Robot WebSocket 改成 ws://localhost:9090
```

**验收**：无需 Supabase 变量也能启动；所有依赖 DB 的页面（audit / missions / user_profiles）呈现空状态而不报错；仪表盘里连上 rosbridge 后能看到摄像头 / 传感器数据，手摇杆可控仿真狗。

### 阶段 3：打开 Nav2 ✅ 已实施

**实施要点**（全部改动限定在 `go2_sim_pkg/`，`bot_navigation` 零改动）：

| 问题 | 对策 |
|---|---|
| `/hokuyo_frame/scan` 的 `header.frame_id` 为空 | `scripts/scan_republisher.py` 订阅后填 `hokuyo_frame` 再发 `/scan` |
| 激光 link 不在 go2 主 URDF 的 TF 树 | `robot_interface.launch.py` 加 `static_transform_publisher base_link→hokuyo_frame (0,0,0.25)` |
| Nav2 需要 `map` frame，阶段 3 无 AMCL/SLAM | 静态 TF `map→odom` 恒等（阶段 4 用 AMCL 替换；长时间运行 odom 漂移会表现为狗在静态地图上滑动，预期之内）|
| `bot_navigation/nav2.launch.py` 的 `lifecycle_manager` 是注释掉的 → Nav2 节点永远 unconfigured | 新增 `launch/nav_extras.launch.py` 独立起一个 `lifecycle_manager_navigation`，一起 autostart `map_server` + 6 个 Nav2 节点 |
| `bot_bringup/bringup.launch.py` 不 include `bot_navigation`（真机上是另开终端 `ros2 launch bot_navigation navigation.launch.py`）→ Nav2 节点不起，`lifecycle_manager` 永远 `Waiting for service controller_server/get_state` | `robot_interface.launch.py` 末尾 include `bot_navigation/launch/navigation.launch.py`，仿真单终端可跑；真机 `go2_pkg` 完全不受影响 |
| 无静态地图，`global_costmap.static_layer` 无数据 | `config/empty_map.pgm/yaml`：10m×10m 带墙小房间（墙厚 0.1m + 两个内部障碍），`map_server.yaml_filename` 用 `$(find-pkg-share go2_sim_pkg)/config/empty_map.yaml` |
| 真机 `nav2_params.yaml` 用 `/<prefix>front_camera/scan` 双摄布局 | `config/nav2_params.yaml` 仿真版：scan 话题统一 `/scan`、加 `sensor_frame: hokuyo_frame`、每节点显式 `use_sim_time: True`；`camera_config.yaml` 前后相机 `type: ""`，触发 `bot_navigation` 里 `<back_obstacle_layer>` 被替换成空串 |

**新增/修改文件清单**：

```
botbrain_ws/src/go2_sim_pkg/
├── config/
│   ├── nav2_params.yaml            [新] 仿真版 Nav2 参数
│   ├── camera_config.yaml          [新] 空前/后相机，禁用 back_obstacle_layer
│   ├── empty_map.yaml              [新] 地图元数据 (0.05m/cell, origin=-5/-5)
│   └── empty_map.pgm               [新] 200×200 带墙小房间
├── launch/
│   ├── robot_interface.launch.py   [改] 追加 scan_republisher / 两个 static TF / include nav_extras
│   └── nav_extras.launch.py        [新] map_server + lifecycle_manager
├── scripts/
│   └── scan_republisher.py         [新] 补 frame_id 的 LaserScan 桥
├── CMakeLists.txt                  [改] install scan_republisher.py
└── package.xml                     [改] 加 sensor_msgs / tf2_ros / nav2_* 依赖
```

**验收清单**：

1. `ros2 topic hz /scan` 稳定输出（≈30 Hz），`ros2 topic echo --once /scan` 看到 `frame_id: hokuyo_frame`
2. `ros2 run tf2_tools view_frames`：**单棵连通 TF 树** `map → odom → base_footprint → base_link → {trunk, hokuyo_frame, ...}`（外加之前的 dummy 小树仍然独立存在，无害）
3. `ros2 lifecycle list /lifecycle_manager_navigation` 显示 `map_server + 6 Nav2 节点` 全部 `active`
4. Rviz：Map（`/map`）显示房间，LaserScan（`/scan`）点打在房间内，Global/Local Costmap 正常
5. Rviz 点 "2D Nav Goal" → 规划出路径 → 仿真狗朝目标点移动并能绕开内部障碍

**跑法**：

```bash
# 终端 A (仿真)
bash go2_simulation/run.sh --rviz

# 终端 B (BotBrain)
cd botbrain_ws
source install/setup.bash
ros2 launch bot_bringup bringup.launch.py
```

**已知限制（留给阶段 4）**：
- `map → odom` 是固定 TF。长时间步态累积的 odom 漂移会让狗相对地图视觉"滑走"
- `hokuyo_frame` 相对 `base_link` 的 (0, 0, 0.25) 是估算值，阶段 4 调 AMCL 时可用点云对齐精调

### 阶段 4：定位 ✅ 已实施（AMCL 路线）

**路线选择**：A 轻路线（`map_server` + `amcl`，2D 激光）。RTAB-Map 需要 RGB-D，留到阶段 5 YOLO 接相机时再考虑。

**改动**（全部在 `go2_sim_pkg/`）：

| 变动 | 文件 | 说明 |
|---|---|---|
| 新增 `/**/amcl:` 参数块 | `config/nav2_params.yaml` | `likelihood_field` 模型；`laser_{min,max}_range` 对齐 hokuyo (0.2–30m)；`base_frame_id: base_footprint`（仿真 odom→base_footprint）；`set_initial_pose: True, (0,0,0)` 与 Gazebo 里狗的生成位姿一致；`scan_topic: /scan` 吃 `scan_republisher` 补过 frame_id 的话题 |
| 启 AMCL 节点 + 加进 lifecycle 托管 | `launch/nav_extras.launch.py` | AMCL 插在 `map_server` 之后、Nav2 节点之前，lifecycle_manager 一次激活全部 8 个节点 |
| 删除 `map→odom` 静态 TF | `launch/robot_interface.launch.py` | 交给 AMCL 发布，避免和 AMCL 冲突 |
| 加 `nav2_amcl` 依赖 | `package.xml` |  |

**验收清单**：

1. `ros2 lifecycle list` 里 `amcl` 也是 `active`，和 `map_server` 并列
2. `ros2 run tf2_tools view_frames`：`map → odom` 这段 TF 的发布者从 `static_tf_map_to_odom` 变成 `amcl`（PDF 里会标注）
3. Rviz 打开 `/particlecloud`：启动时是一团发散粒子云，手动控狗走一圈后粒子云收敛成一小簇
4. 狗在 Gazebo 里走一段距离（例如前进 2m），Rviz 里机器人模型**不再相对地图漂走**，保持和 LaserScan 对齐
5. 仿真 reset（在 Gazebo 里把狗拖到别处）后，Rviz 点 **2D Pose Estimate** 给 AMCL 重设初始位姿，粒子云应在数秒内重新收敛

**启动后初始化流程**：

- 狗默认从 Gazebo 原点 (0, 0, 0) spawn；AMCL 的 `set_initial_pose` 也配了 (0, 0, 0)，启动即已定位——理论上不用手动设
- 如果仿真里狗初始朝向不是 yaw=0，或者你中途把狗拖到别处，去 Rviz 点 **2D Pose Estimate**，在地图上点击给狗的近似位姿

**Gazebo world 对齐**：

原 CHAMP 的 `go2_config/worlds/default.world` 只有地面 + 太阳，laser 打不到任何东西，AMCL 没有观测→粒子云永远是先验、不收敛。新增：

- `botbrain_ws/src/go2_sim_pkg/worlds/small_room.world`：与 `empty_map.pgm` 几何完全对齐的 SDF（外墙 10m×10m，厚 5cm 高 80cm；两个内部长条障碍 (-1.00, 0.95) 2.0×0.1 和 (2.05, -2.00) 0.1×2.0）
- `go2_simulation/run.sh` 新增 `--world` 参数，默认 `small_room`：
  ```bash
  bash run.sh                            # 默认 small_room
  bash run.sh --rviz                     # small_room + rviz
  bash run.sh --rviz --world empty       # 回退 go2_config/default.world（空地）
  bash run.sh --world /abs/path/to.world # 用自定义 world
  ```
- 这样 Gazebo 里也能看到墙，laser 打上去 AMCL 才有观测更新，粒子云能真正收敛、Rviz 里的 `/map` 和 `/scan` 在视觉上会重合

**已知限制**：

- AMCL 在**对称环境**（例如空地图或纯方房间）粒子云难以收敛到唯一解，测试用的"带墙小房间+两个内部障碍"足以打破对称。若改回空地图，需要注意这一点
- 在仿真器的 teleport（`gz model --model go2 --pose ...`）之后 AMCL 会判定为 kidnapped，需要手动 2D Pose Estimate 重设

#### 阶段 3 → 4 间发现的坑：Gazebo 激光从未真正工作

阶段 3 初版以为 `/hokuyo_frame/scan` 在发数据，实际是：
- `go2_description/xacro/robot.xacro` **默认没 include `laser.xacro`** —— Gazebo 里根本没有 `front_laser` sensor
- `ros2 topic list` 里之所以出现 `/hokuyo_frame/scan`，是因为 `scan_republisher.py` 和 rviz2 订阅了它；订阅会让 topic 登记，但 `Publisher count: 0`
- AMCL 订了 `/scan` 但永远收不到数据 → 不产生 `map→odom` TF → Nav2 costmap 全部报 `Invalid frame "map"`

**修复**（改动汇总）：

| 文件 | 变动 |
|---|---|
| `go2_simulation/.../go2_description/xacro/robot.xacro` | 新增一行 `<xacro:include filename="...laser.xacro"/>` |
| `go2_simulation/.../go2_description/xacro/laser.xacro` | `samples` 40→360；`min/max_angle` 改成 -π~π（原来是 0~2π，但 AMCL 惯用 -π~π 更稳）；`range.max` 3.5→10.0；`update_rate` 50→15 Hz（见下） |
| `botbrain_ws/src/go2_sim_pkg/config/nav2_params.yaml` | `sensor_frame: hokuyo_frame` → `front_laser`（局部+全局 costmap）；`amcl.laser_{min,max}_range` → 0.15/10.0 |
| `botbrain_ws/src/go2_sim_pkg/launch/robot_interface.launch.py` | 删除 `scan_republisher` Node；删除 `static_tf_base_to_hokuyo`（URDF 自带 `front_laser`） |
| `botbrain_ws/src/go2_sim_pkg/scripts/scan_republisher.py` | 删除（不再需要） |
| `botbrain_ws/src/go2_sim_pkg/CMakeLists.txt` | `install(PROGRAMS)` 列表去掉 `scan_republisher.py` |

**二次踩坑：laser 频率调过高打爆 CHAMP EKF**。laser.xacro 默认 `update_rate=50`，配合 `samples=360` = 18000 ray/s，在中端笔电上让 Gazebo sim_time 跑不满，CHAMP 的 `base_to_footprint_ekf` 反复报 `Failed to meet update rate! Took 0.3~0.4 seconds`，直接导致 `/odom` 话题与 `odom→base_footprint` TF 都**停发**，AMCL 卡在 `unconfigured`。把 `update_rate` 降到 **15 Hz** 即可恢复（Nav2 costmap 默认 5 Hz、AMCL 10 Hz 以内就够，15 Hz 留点余量）。现象比根因诡异很多，判断要点：

- `ros2 topic hz /odom` → `does not appear to be published yet`
- 仿真终端反复刷 `ekf_node`: `Failed to meet update rate!`
- `ros2 lifecycle get /amcl` 停在 `unconfigured`

**经验教训**：
1. 接入新仿真器时，"topic 名在 list 里出现"≠"有数据"。必须用 `ros2 topic info -v` 看 Publisher count，或 `ros2 topic hz` 看频率。
2. 给仿真加传感器/增加射线数前，**先看 Gazebo real-time factor**。低配机器上 laser ray trace 很容易成为瓶颈。

**阶段 4 最终验收结果**（✅ 已通过）：

```
ros2 lifecycle get /amcl   → active [3]
ros2 lifecycle get /map_server → active [3]
ros2 run tf2_ros tf2_echo map odom   → 打印真实 transform（rate ≈ 15Hz）
ros2 run tf2_tools view_frames       → map → odom → base_footprint → base_link
                                        → {front_laser, trunk, 4 × leg} 完整连通
                                      dummy 小子树（sim_dummy_base → interface_link
                                        → botbrain_base → botbrain_case）独立存在
```

### 阶段 5：仿真 RGB-D 相机 + YOLO（0.5–1 天）✅ 已落地

**核心思路**：在 `anujjain-dev/unitree-go2-ros2` 的 `go2_description` 里加一个 `camera.xacro`，用 Gazebo `libgazebo_ros_camera.so`（`sensor type="depth"`）一次性发 RGB + 深度 + 内参 + 点云，话题命名完全对齐真机 `realsense2_camera`（见 `bot_localization/realsense.launch.py`），使 `bot_yolo`、后续 RTAB-Map 都能零改动地消费仿真数据。

**落地要点**：

1. 新增 `go2_simulation/.../go2_description/xacro/camera.xacro`
    - 挂到 `base_link`（`xyz="0.29 0 0.06"` 模拟前置 D455 位置）
    - 单独给一个 `front_camera_color_optical_frame` 光学坐标系（REP 103：右-下-前），Gazebo plugin 用它做 `frame_name`，图像消息天然符合 ROS 约定
    - `640×480 @ 15 Hz`、`horizontal_fov=1.2 rad`、`clip 0.1~10 m`、`stddev 0.007` 高斯噪声
    - Plugin remapping：
      | Gazebo 原话题 | 重映射为 | 对应真机 |
      |---|---|---|
      | `~/image_raw` | `color/image_raw` | `realsense/color/image_raw` |
      | `~/camera_info` | `color/camera_info` | `realsense/color/camera_info` |
      | `~/depth/image_raw` | `depth/image_rect_raw` | `realsense/depth/image_rect_raw` |
      | `~/depth/camera_info` | `depth/camera_info` | `realsense/depth/camera_info` |
      | `~/points` | `depth/color/points` | `realsense/depth/color/points` |
2. `robot.xacro` 加一行 `<xacro:include filename="...camera.xacro"/>`（和阶段 3 的 `laser.xacro` 一个模式）
3. `botbrain_ws/src/go2_sim_pkg/worlds/small_room_with_person.world`（新建）
    - 复用 `small_room.world` 的四面墙 + 两块内部障碍（几何仍与 `empty_map.pgm` 对齐，AMCL/静态地图无需重训）
    - 额外 include `model://person_standing`（COCO "person"，Gazebo Classic 自带）和两个 `construction_cone`
4. `botbrain_ws/src/go2_sim_pkg/launch/yolo.launch.py`（新建）
    - LifecycleNode 包 `bot_yolo/yolo_node`
    - 默认 `pt_path=$HOME/.cache/ultralytics/yolo11n.pt`（规避 bot_yolo 硬编码 `/root/.cache`）
    - `autostart:=true`：`TimerAction(2 s)` + `EmitEvent(Configure)` + `RegisterEventHandler(inactive → Activate)` 自动走完生命周期，免去阶段 5 验收时手动调 `ros2 lifecycle set`
    - 注入 `use_sim_time: true`
5. `go2_simulation/run.sh`：`resolve_world_path` 放宽成 `small_room|small_room_with_person` 两个合法值
6. `go2_sim_pkg/package.xml`：`<exec_depend>bot_yolo</exec_depend>` + `<depend>lifecycle_msgs</depend>`

**为何不复用真机的 `bot_localization/realsense.launch.py`？**
真机 launch 固定起 `realsense2_camera_node` 去打真硬件驱动；仿真里没有任何 USB realsense，节点会立刻崩。话题层一旦对齐，上游（YOLO、RTAB-Map）根本不在乎数据是仿真还是真机，所以阶段 5 只做话题兼容而不复用真机 launch。

**频率权衡**：真机 realsense 受 USB 3 带宽限制到 `640×480@6`；仿真没这个限制，15 Hz 对 Gazebo 的 CPU 压力可接受（同阶段 3 激光从 50 Hz 调回 15 Hz 的教训，相机也不冒进），既满足 YOLO 实时性，又给后续 RTAB-Map 的里程图留足帧率。CPU 吃满时再调回 10 Hz 即可。

**验收**：

```bash
# 终端 A
bash go2_simulation/run.sh --rviz --world small_room_with_person

# 终端 B
cd botbrain_ws && source install/setup.bash
ros2 launch bot_bringup bringup.launch.py

# 终端 C
source install/setup.bash
ros2 launch go2_sim_pkg yolo.launch.py
```

- [ ] `ros2 topic list | grep front_camera` 有 5 个相机话题
- [ ] `ros2 topic hz /front_camera/color/image_raw` 稳定 ≈15 Hz
- [ ] `ros2 topic echo --once /front_camera/color/camera_info` → `frame_id: front_camera_color_optical_frame`
- [ ] `view_frames` 树里出现 `base_link → front_camera_link → front_camera_color_optical_frame`
- [ ] Rviz `Image` 订 `/front_camera/color/image_raw`：看到 Gazebo 视角画面；订 `/front_camera/depth/image_rect_raw`：伪彩深度图
- [ ] Rviz `PointCloud2` 订 `/front_camera/depth/color/points`：前向深度点云
- [ ] `ros2 lifecycle list /yolo_node` 10 s 内变成 `active`
- [ ] 狗走到 `person_standing` 前：`/yolo/detections` 有 `cls=person`；Rviz 订 `/yolo/image` 看到 BBox + label

**已知限制**：

- `bot_yolo` 走 TensorRT FP16 engine，硬依赖 NVIDIA GPU + CUDA + TRT；无 GPU 环境 `on_configure` 会失败——这是真机同款行为，不是阶段 5 的 bug
- Gazebo 默认模型库需要一次联网首启才能把 `person_standing`、`construction_cone` 拉到 `~/.gazebo/models`；离线环境可改用本地 mesh

**当前开发机裁剪（AMD GPU / 无 N 卡）**：

- 本仓库开发机 GPU 为 AMD `1900 rev cc`，`lspci` 无 `nvidia-smi` / `nvcc` / `tensorrt`，故阶段 5 按 **6/7 项** 验收：
    - 完成：1–5（相机话题 / TF / Rviz RGB / 深度 / 点云）——仿真相机集成的架构价值已完整交付
    - 延后：6（`yolo_node` 进 active）、7（`/yolo/detections` 含 person）——硬件到位即可复验，代码全部保留
- 上真机 `go2_pkg`（车载 N 卡）时阶段 5 全 7 条都能过；`bot_yolo` 未被改动，真机行为零回归
- 对阶段 6 无任何阻碍：RTAB-Map 只用 RGB-D + TF，与 YOLO 无依赖

### 阶段 6：RTAB-Map SLAM 建图 + 定位（0.5–1 天）✅ 已落地

**目标**：把前端 Maps 页的 8 个 service 从 stub 替换成真实 RTAB-Map 管道，实现 new/save/load/delete 地图的闭环。RTAB-Map 纯 CPU 可跑，与阶段 5 的 YOLO 无耦合。

**与真机 `bot_localization` 架构的映射**：

真机四件套 = `realsense.launch.py` + `rtabmap.launch.py` + `rtab_manager.launch.py` + `map_odom.launch.py`。仿真里：

- `realsense.launch.py` 替换为 Gazebo 相机 plugin（阶段 5 已发话题）
- `rtabmap.launch.py` 在仿真里必须重新声明（`use_sim_time` 硬编码 False，必须改 True）——新建 `go2_sim_pkg/launch/rtabmap.launch.py` 同时 include rtab_manager 并自动走 lifecycle
- `map_odom.launch.py` 不 include——CHAMP 自己发 `/odom`，不需要额外桥接

**关键实现**：

- **`go2_sim_pkg/launch/rtabmap.launch.py`**（新文件，6 个 entities）：
    - `topic_tools/relay`：Gazebo `/front_camera/depth/image_rect_raw` → 真机约定名 `/front_camera/aligned_depth_to_color/image_raw`。仿真里 depth 和 RGB 已同 optical frame，relay 只是改名不动数据
    - `rtabmap_slam/rtabmap` 节点：与真机 `rtabmap_single_camera.launch.py` 参数一致，唯独 `use_sim_time=True`、`Mem/IncrementalMemory` 按 `mode:=mapping|localization` 动态切
    - `bot_localization/rtab_manager.py` LifecycleNode：`robot_model=go2_sim` 让它扫 `go2_sim_pkg/maps/`；TimerAction(8 s) + OnStateTransition 自动走 configure → activate
- **`BOTBRAIN_RTABMAP=1` 环境变量开关**（不改 `bot_bringup`）：
    - `robot_interface.launch.py` 检测到 → 不起 `go2_sim_stub_mapping.py`（让真 rtab_manager 独占 service）
    - `nav_extras.launch.py` 检测到 → 不起 `amcl` + `map_server`（rtabmap 独占 `map → odom`）
    - `lifecycle_manager_navigation` 托管节点列表同步去掉 `map_server` + `amcl`，只留 6×Nav2，避免 autostart 卡死
- **`go2_sim_pkg/maps/`** 目录新建，`.gitkeep` 占位。rtab_manager 默认扫这里，`.db` 保存路径由它内部构造（基于 `robot_model` 参数 + `get_package_share_directory` 往上 4 级到源码目录）

**启动方式**（三终端）：

```bash
# 终端 A：仿真
bash go2_simulation/run.sh --rviz

# 终端 B：bringup — 注意环境变量
cd botbrain_ws && source install/setup.bash
BOTBRAIN_RTABMAP=1 ros2 launch bot_bringup bringup.launch.py

# 终端 C：RTAB-Map
source install/setup.bash
ros2 launch go2_sim_pkg rtabmap.launch.py            # 默认 mapping
# ros2 launch go2_sim_pkg rtabmap.launch.py mode:=localization
# ros2 launch go2_sim_pkg rtabmap.launch.py database_path:=/abs/path/room1.db
```

**为什么用环境变量而不是 LaunchArg**：`bot_bringup/bringup.launch.py` include `go2_sim_pkg/robot_interface.launch.py` 时没透传 launch_arguments。改 `bot_bringup` 违反"不改 bot_*"原则，给 `robot_config.yaml` 加字段又需要改配置文件切模式。环境变量是最小侵入：一行 `BOTBRAIN_RTABMAP=1` 前缀就能切，两个 sim launch 共享同一个检测函数 `_rtabmap_mode_on()`。

**验收**（7 项）：

- [x] 终端 B 日志打 `BOTBRAIN_RTABMAP=1 -> skipping stub_mapping` 和 `skipping map_server + amcl`
- [x] 终端 C 10 s 内 `ros2 lifecycle get /rtab_manager` 返回 `active`
- [ ] `ros2 service list | grep -E "list_db_files|set_mapping|save_database|load_database|delete_database|get_current_database|set_default_map|set_localization"` 8 个全在（由 rtab_manager 提供）
- [ ] `ros2 run tf2_tools view_frames` 里 `map → odom` broadcaster = `rtabmap`
- [ ] Rviz 加 Map display 订 `/rtabmap/grid_map`，遥控狗走动时 grid 实时扩展
- [ ] `ros2 service call /save_database ... {}` success → `ls botbrain_ws/src/go2_sim_pkg/maps/` 看到 `.db` 文件且 >0 KB
- [ ] 前端 Maps 页完整走 new → 遥控建图 → save → reload → delete 流程

**已知踩坑（提前记录）**：

| 现象 | 原因 | 处理 |
|---|---|---|
| `rtab_manager` 卡在 configure | rtabmap 节点的 3 个 Empty service 还没 advertise（CHAMP / 相机话题尚未稳态） | TimerAction 已延 8 s，rtab_manager 自己还有 60 s `wait_for_service` 兜底。实在不行重启终端 C |
| `/rtabmap/grid_map` 永远 0 Hz | approx_sync 拼不上 RGB+Depth+Odom | 检查 depth relay 是否起、`/odom` 是否有值；`ros2 topic echo --once /rtabmap/info` 看 `approx_sync_drop_rate` |
| 同时存在两个 `map→odom` 发布者 | 忘了 `BOTBRAIN_RTABMAP=1` | 重启终端 B |


---

## 6. 风险清单与对策

| 风险 | 触发概率 | 对策 |
|---|---|---|
| anujjain-dev README 声明 Gazebo+Nav2 未完成，需补 `ros2_control` / transmission / 插件 | 高 | 阶段 2 预留时间；必要时参考 `champ` 社区 Gazebo example |
| CHAMP 内部硬编码 frame 名，与 `{robot_name}/` 前缀冲突 | 中 | 用 `tf_prefix` 参数；不行就 `static_transform_publisher` 补桥 |
| 下游节点 `use_sim_time` 漏设 | 高 | 在 `go2_sim_pkg` launch 里统一注入；写 checklist |
| Gazebo Classic 11 已 EOL，某些包要换 `ros_gz` | 低 | 第一阶段锁 Classic，后续再考虑迁移 |
| bot_rosa / state_machine 调用仿真没有的服务导致卡住 | 高 | stub 服务节点兜底，全部返回 success |
| 真机 `nav2_params.yaml` 激光源是 `utlidar/cloud`（点云），仿真是 `scan`（激光）| 中 | 独立 `nav2_params_sim.yaml`，不共用 |
| Docker + GPU + Gazebo + X11 首次调通困难 | 高 | 先宿主机，Docker 放到功能全部稳定后 |
| 真机 URDF 被污染（加了 Gazebo 标签影响真机运行）| 中 | 坚持 sim 单独一份 xacro，`<xacro:include>` 复用几何，不修改真机文件 |

---

## 7. 不踩的弯路（明确放弃）

- ❌ 在 `go2_sim_pkg` 里复刻 CHAMP / 步态控制逻辑
- ❌ 在仿真仓库里重写一份 Nav2 / SLAM
- ❌ 一开始就 Docker 化
- ❌ 一上来就 Fortress + ros_gz
- ❌ 修改 `go2_pkg`（真机）的 xacro / 服务签名
- ❌ 把 `go2_simulation/` 放进 `botbrain_ws/src/`
- ❌ 阶段 2 未通过就直接上 Nav2 / YOLO

---

## 8. 交付物清单

### 代码/配置
- [ ] `go2_simulation/` 仓库接入（submodule 或 vendor）
- [ ] `botbrain_ws/src/go2_sim_pkg/` 全部文件
- [ ] `robot_config.yaml` 模板增加 `go2_sim` 示例段

### 文档
- [ ] `docs/go2_sim_quickstart.md`：两终端启动步骤
- [ ] `docs/go2_sim_topic_contract.md`：话题 / 服务契约清单
- [ ] 本文件（计划 / 追踪用）

### 验收脚本（可选但推荐）
- [ ] `scripts/check_sim_contract.sh`：自动检查 §3 列出的话题 / 服务是否齐全

---

## 9. 时间估算（单人）

| 阶段 | 乐观 | 现实 | 悲观 |
|---|---|---|---|
| 0 架构准备 | 0.5d | 0.5d | 1d |
| 1 仿真跑通 | 1d | 1.5d | 3d |
| 2 **桥接 BotBrain** | 2d | 3d | 5d |
| 3 Nav2 | 1d | 2d | 3d |
| 4 定位 | 1d | 2d | 4d |
| 5 YOLO | 0.5d | 1d | 2d |
| 6 RTAB-Map SLAM | 0.5d | 1d | 2d |
| **合计** | **6.5d** | **11d** | **20d** |

> 阶段 2 是瓶颈。如果阶段 2 拖超过 5 天，说明 anujjain-dev 仓库完成度不够，此时应**评估是否切换底座**（如 `unitree_mujoco` 或社区其他 Go2 Gazebo 工程），而不是继续硬填。

---

## 10. 下一步

1. 确认计划 ✅
2. 阶段 0 动手：创建 `go2_simulation/` 与 `go2_sim_pkg/` 骨架
3. 阶段 1：跟随 anujjain-dev README 本机跑通
4. 阶段 2：动真格
