# go2_sim_pkg

> BotBrain 接入 Go2 **仿真**的薄适配层。对应 `learn_doc/go2_sim_接入计划.md` **阶段 2 + 阶段 3 + 阶段 4 + 阶段 5 + 阶段 6**。

## 它做什么

对上层（`bot_bringup` / `twist_mux` / `bot_navigation` / `bot_rosa` / 前端）来说，`go2_sim_pkg` 扮演的角色和真机 `go2_pkg` 一致：提供 `robot_interface.launch.py`、`{xacro|urdf}/robot.*`、`go2_sim_setup.bash`，让 `robot_config.yaml` 里把 `robot_model` 设成 `go2_sim` 之后，整套 BotBrain bringup 流程不需要改一行代码就能跑起来。

它**不做**什么：
- 不启动 Gazebo。真正的仿真由独立工作区 `go2_simulation/`（CHAMP + Gazebo Classic）在另一个终端启动
- 不发布真实 Go2 URDF / TF。那是仿真自己的事
- 不实现 Sport API 的物理动作——仿真里没有；服务层用 stub 兜底

## 组成

```
go2_sim_pkg/
├── package.xml
├── CMakeLists.txt
├── go2_sim_setup.bash            # robot_select.sh 会按 robot_model 自动 source
├── launch/
│   ├── robot_interface.launch.py # bringup.launch.py 会按包名 include（识别 BOTBRAIN_RTABMAP 环境变量）
│   ├── nav_extras.launch.py      # [阶段3] map_server + lifecycle_manager（BOTBRAIN_RTABMAP=1 时跳过 AMCL/map_server）
│   ├── yolo.launch.py            # [阶段5] 便捷启动 bot_yolo + 自动走 lifecycle
│   └── rtabmap.launch.py         # [阶段6] 仿真专用 RTAB-Map SLAM + 真 rtab_manager 自动激活
├── xacro/
│   └── robot.xacro               # 最小 dummy URDF（含 interface_link 占位）
├── scripts/
│   ├── go2_sim_stub_services.py  # 13 个 Sport-mode 服务的 stub
│   └── go2_sim_stub_mapping.py   # 7 个 RTAB-Map 管理服务的 stub
├── config/                       # [阶段3]
│   ├── nav2_params.yaml          # Nav2 仿真参数（scan→/scan, sensor_frame=front_laser）
│   ├── camera_config.yaml        # front/back 置空：禁用 obstacle_layer_back
│   ├── empty_map.yaml            # 静态地图元数据
│   └── empty_map.pgm             # 10m×10m 带墙小房间
├── worlds/                       # [阶段4 拓展; 阶段5 新增 with_person]
│   ├── small_room.world              # 与 empty_map.pgm 几何对齐的 Gazebo SDF
│   └── small_room_with_person.world  # [阶段5] 同一房间 + 内嵌 box 拟人/拟 cone（纯离线，不拉 model DB）
├── maps/                         # [阶段6] RTAB-Map 数据库目录（rtab_manager list/save/load/delete 的工作区）
│   └── .gitkeep
└── go2_sim_pkg/
    └── __init__.py
```

## 运行时契约（和 `go2_pkg` 的区别）

| 接口 | 真机 `go2_pkg` | 仿真 `go2_sim_pkg` |
|---|---|---|
| 订阅 `cmd_vel_out` | 直接下发到 unitree_api | 通过 `topic_tools/relay` 转到 `/cmd_vel` 给 CHAMP |
| 发布 `odom/imu/joint_states/pointcloud/TF` | `go2_read.py` 做 | 由 Gazebo 插件原生发布（无前缀） |
| 13 个 Sport-mode 服务 | `go2_write.py` 实调 | `go2_sim_stub_services.py` 返回 success |
| RTAB-Map 管理服务（`/list_db_files`、`/get_current_database`、`/load_database`、`/set_mapping`、`/set_localization`、`/save_database`、`/delete_database`） | `bot_localization/rtab_manager.py` 真实挂 RTAB-Map | `go2_sim_stub_mapping.py` 用内存态 stub（Maps 页不再爆 `Service ... does not exist`） |
| 视频流 | `go2_video_stream.py`（WebRTC）| 阶段 5 由 Gazebo `libgazebo_ros_camera.so` 直接发 `/front_camera/color/image_raw`、`/front_camera/depth/image_rect_raw`（REP 103 光学坐标系） |
| URDF | 真实 Go2 描述（22 处 prefix） | 仅 `sim_dummy_base` + `interface_link` 占位 |

## 为什么用 dummy URDF 而不是真实 Go2 URDF

`bot_bringup/bringup.launch.py` 固定 include `bot_description`，后者会起 `robot_state_publisher` 加载 `{robot_model}_pkg/xacro/robot.xacro`。如果这里放真实 Go2 URDF：

- 仿真器自己也起了 `robot_state_publisher`（CHAMP 一套）
- 两边都发布同样的 TF（`base_link/trunk/...`）→ 冗余、时间戳混乱（墙钟 vs sim_clock）

所以 `go2_sim_pkg/xacro/robot.xacro` 只声明两个独立 dummy frame：

- `sim_dummy_base`：dummy 子树根节点
- `interface_link`：满足 `bot_description` 里 `interface_link → botbrain_base` 静态 TF 的需要

这两个 frame 名不会出现在仿真自己的 URDF 里，不会和 `base_link/trunk/...` 冲突。

**桥接到仿真 TF 树**：`robot_interface.launch.py` 另起一个 `tf2_ros/static_transform_publisher`（`static_tf_sim_body_to_dummy`）把 `base_link → sim_dummy_base` 连起来。没有这条边，dummy 子树就是孤岛——RViz 刚打开能渲染模型（初始位姿），但 TF 缓存稳定后就会给每个 dummy 链接报 `No transform from [interface_link]/[sim_dummy_base] to [odom]`。桥接后完整链路是 `odom → base_footprint → base_link → sim_dummy_base → interface_link → botbrain_base`，RViz 和 Nav2 都不再抱怨。

> 故意挂在 `sim_dummy_base`（不是 `interface_link`）：`robot_state_publisher` 已经发布 `sim_dummy_base → interface_link`，TF 不允许同一个 child 有两个 parent。

## 启用方式

### 1) 切换配置

```bash
cp botbrain_ws/robot_config.go2_sim.example.yaml botbrain_ws/robot_config.yaml
```

关键字段：
- `robot_name: ""` ——空字符串，不加命名空间/前缀，与仿真默认对齐（阶段 2 简化）
- `robot_model: "go2_sim"` ——选中本包
- `description_file_type: "xacro"` ——加载 dummy xacro

### 2) 构建 BotBrain 工作区

```bash
cd botbrain_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-skip g1_pkg
source install/setup.bash
```

> **为什么要 `--packages-skip g1_pkg`？**
> `g1_pkg`（宇树 G1 双足）依赖 Unitree 官方 C++ SDK `unitree_sdk2`，未装会导致 `find_package(unitree_sdk2)` 失败，进而把 colcon 并行调度中尚未开始的包一并 abort（`bot_bringup` 被 Aborted 只是副作用，不是它自身有问题）。Go2 仿真用不上 G1，跳过即可。若你以后要真机 G1，请按 Unitree 文档安装 `unitree_sdk2` 到 `/opt/unitree/lib/cmake/` 或通过 `CMAKE_PREFIX_PATH` 暴露。

（**不要**在同一个 shell 里先 source `go2_simulation/install/setup.bash`——两个工作区保持分离，仿真和 BotBrain 通过 ROS topic 在运行时对话。）

### 3) 两终端启动

**终端 A（仿真）**：
```bash
bash go2_simulation/run.sh --rviz                 # 默认 small_room.world（带墙，阶段 4 推荐）
bash go2_simulation/run.sh --rviz --world empty   # 回到原空地（CHAMP 上游默认）
```

**终端 B（BotBrain）**：
```bash
cd botbrain_ws
source install/setup.bash
ros2 launch bot_bringup bringup.launch.py
```

## 阶段 3 新增（Nav2 打通）

以"只在仿真侧补，不动 `bot_navigation`"为原则：

| 缺口 | 补丁 |
|---|---|
| `go2_description/xacro/robot.xacro` 默认不 include `laser.xacro`，Gazebo 里根本没激光 sensor（阶段 3 初版误判为"有 publisher"） | 给 `go2_simulation/.../robots/descriptions/go2_description/xacro/robot.xacro` 加 `xacro:include laser.xacro`；把 `laser.xacro` 的 `samples` 40→360、`max_angle` 调到 -π~π、`range max` 3.5→10.0，让 AMCL/costmap 有足够信息；`update_rate` 50→15 Hz 避免 CHAMP EKF 被打爆（详见计划文档"二次踩坑"） |
| 无 AMCL/SLAM，Nav2 却要 `map` frame | static TF `map→odom` 恒等（阶段 4 用 AMCL 替换） |
| `bot_navigation/nav2.launch.py` 的 `lifecycle_manager` 是注释掉的 | `nav_extras.launch.py` 独立起 `lifecycle_manager_navigation`，autostart `map_server` + 6 个 Nav2 节点 |
| `bot_bringup` 不 include `bot_navigation`（真机靠另开终端起）| `robot_interface.launch.py` 里 include `bot_navigation/launch/navigation.launch.py`——仿真单终端可跑，不影响真机 `go2_pkg` |
| 无静态地图 | `config/empty_map.{pgm,yaml}`：10m×10m 带墙小房间 + 两个内部障碍 |
| `nav2_params.yaml` 真机版用双 D455、前后相机 `/scan` | 仿真版 `config/nav2_params.yaml`：scan 源统一 `/scan`、`sensor_frame: front_laser`（URDF 里 laser.xacro 的 link 名），每节点显式 `use_sim_time: True`；`config/camera_config.yaml` 前后相机 `type: ""` 触发 `bot_navigation` 把 `<back_obstacle_layer>` 替换成空串 |

### 阶段 3 验收

1. `ros2 topic info /scan -v` 显示 `Publisher count: 1`（gazebo）；`ros2 topic hz /scan` 稳定（≈50 Hz）；`ros2 topic echo --once /scan` 看到 `frame_id: front_laser`
2. `ros2 run tf2_tools view_frames` 出现连通树 `map → odom → base_footprint → base_link → {trunk, front_laser, sim_dummy_base → interface_link → botbrain_base, ...}`（dummy 小子树通过 `static_tf_sim_body_to_dummy` 挂在 `base_link` 下）
3. `ros2 lifecycle list /lifecycle_manager_navigation` 里 7 个托管节点全 `active`
4. Rviz：Map 显示小房间，LaserScan 点打墙上，Global/Local Costmap 正常
5. Rviz 点 "2D Nav Goal" → 规划路径 → 仿真狗走到目标点并绕开障碍

## 阶段 2 验收清单

对照 `learn_doc/go2_sim_接入计划.md` §5 阶段 2：

- [ ] `ros2 node list` 能同时看到仿真侧节点（`gazebo`、`champ_controller`、`robot_state_publisher`）和 BotBrain 侧节点（`twist_mux`、`cmd_vel_relay_to_sim`、`go2_sim_stub_services`、`go2_sim_stub_mapping`、`botbrain_state_publisher`、`robot_state_publisher`）
- [ ] 手柄或网页前端发命令，`ros2 topic echo /cmd_vel_out` 能看到消息，仿真狗会走
- [ ] `ros2 service list` 里有 `mode / pose / body_height / ... / obstacle_avoidance` 共 13 个 Sport-mode 服务
- [ ] 调用任一 stub 服务返回 `success=True`（例：`ros2 service call /body_height bot_custom_interfaces/srv/BodyHeight '{height: 0.35}'`）
- [ ] rosbridge WebSocket 启动成功，前端能连（端口 9090）
- [ ] **`view_frames` 里是一棵连通 TF 树**：仿真主干 `odom→base_footprint→base_link→trunk→...` 上，`base_link` 下面挂 `sim_dummy_base→interface_link→botbrain_base`（由 `static_tf_sim_body_to_dummy` 桥接）——RViz 的 Fixed Frame=`odom` 下不应再出现 `No transform from [interface_link]/[sim_dummy_base] to [odom]`

## 已知非问题（见过别慌）

| 现象 | 原因 | 处理 |
|---|---|---|
| `view_frames` 里 dummy 子树挂在 `base_link` 下 | `static_tf_sim_body_to_dummy` 刻意把它桥到仿真 TF 树 | 正常，消除 RViz 的 `No transform to [odom]` |
| bot_description 里的 `botbrain_static_tf_node` 发 `interface_link→botbrain_base` | 为兼容真机路径保留 | dummy 里有 `interface_link`，无警告 |
| Nav2 在 sim_time 下不工作 | 本阶段不传 `use_sim_time` | 阶段 3 `bot_navigation` 专门处理 |
| 调用 stub 服务后机器人姿态没变化 | stub 只返回 success，不执行 | 符合设计；想真动作要接 CHAMP 姿态接口 |

## 阶段 4 新增（AMCL 定位）

| 变动 | 说明 |
|---|---|
| `config/nav2_params.yaml` 加 `/**/amcl:` | `likelihood_field` 模型，laser 量程 0.15–10m 对齐 `laser.xacro` 的 ray 参数，`base_frame_id: base_footprint`，`set_initial_pose: True (0,0,0)` 与仿真 spawn 对齐 |
| `nav_extras.launch.py` 增 AMCL Node | 插入 lifecycle_nodes 列表（顺序：map_server → amcl → controller_server ...），由同一个 `lifecycle_manager_navigation` 一并 autostart |
| `robot_interface.launch.py` 删 `map→odom` 静态 TF | 交给 AMCL，避免两个 publisher 打架 |
| `package.xml` 加 `nav2_amcl` 依赖 |  |

### 阶段 4 验收

1. `ros2 lifecycle list` → `amcl` 也在 `active` 列表
2. `ros2 run tf2_tools view_frames` → `map → odom` 的 broadcaster 从 `static_tf_map_to_odom` 变成 `amcl`
3. Rviz 订阅 `/particlecloud`：启动时发散，手控走一圈后收敛成小簇
4. 走一段距离，机器人模型**不会相对地图漂走**
5. 仿真里把狗拖到别处 → Rviz 点 **2D Pose Estimate** 重设 → 粒子云数秒内重新收敛

## 阶段 5 新增（RGB-D 相机 + YOLO）

| 变动 | 说明 |
|---|---|
| `go2_description/xacro/camera.xacro`（新文件） | Gazebo `libgazebo_ros_camera.so` + `sensor type="depth"`：同一传感器同时发 RGB + depth + camera_info；话题通过 remapping 对齐真机 realsense：`/front_camera/color/image_raw`、`/front_camera/color/camera_info`、`/front_camera/depth/image_rect_raw`、`/front_camera/depth/camera_info`、`/front_camera/depth/color/points`。640×480 @15 Hz，FOV 1.2 rad |
| `go2_description/xacro/robot.xacro` 加 include | 和 `laser.xacro` 同级挂到 `base_link` 上方前倾位置（`xyz="0.29 0 0.06"`），并单独起 `front_camera_color_optical_frame`（REP 103 右-下-前） |
| `worlds/small_room_with_person.world`（新） | 复用 small_room 的墙/障碍，额外用内嵌 SDF box 拼一个拟人（1.75 m 高，三段式：腿/躯干/头）和两根圆柱拟 cone。**不**用 `model://person_standing`——那条路径会触发 gzserver 联网拉 `app.gazebosim.org`，国内常超时导致 `spawn_entity.py` 30 s 后退出、机器人压根不生成。纯内嵌几何离线可跑。若要验 YOLO，把 `person_proxy` 段替换成 `<include><uri>model://person_standing</uri></include>` 即可 |
| `launch/yolo.launch.py`（新） | LifecycleNode 包装 `bot_yolo/yolo_node`；默认 `pt_path=$HOME/.cache/ultralytics/yolo11n.pt`（避开 root 路径）；`autostart:=true` 自动走 `configure → activate`（TimerAction 延迟 2 s 让 node 上线） |
| `run.sh --world small_room_with_person` | `resolve_world_path` 扩展成同时识别 `small_room` 和 `small_room_with_person` |
| `package.xml` | 加 `<exec_depend>bot_yolo</exec_depend>`、`<depend>lifecycle_msgs</depend>` |

### 话题契约（与真机 realsense2_camera 一致）

| 话题 | 类型 | 频率 | frame_id |
|---|---|---|---|
| `/front_camera/color/image_raw` | `sensor_msgs/Image` (rgb8) | 15 Hz | `front_camera_color_optical_frame` |
| `/front_camera/color/camera_info` | `sensor_msgs/CameraInfo` | 15 Hz | 同上 |
| `/front_camera/depth/image_rect_raw` | `sensor_msgs/Image` (32FC1, 单位 m) | 15 Hz | 同上 |
| `/front_camera/depth/camera_info` | `sensor_msgs/CameraInfo` | 15 Hz | 同上 |
| `/front_camera/depth/color/points` | `sensor_msgs/PointCloud2` | 15 Hz | 同上 |

### 为什么 15 Hz 而不是真机的 6 Hz？
- 真机 realsense 受 USB 带宽限制到 `640×480@6`；仿真里走 ROS DDS，链路更便宜
- 留足帧率给阶段 6 RTAB-Map 的里程图权重算法；实测 CPU 影响可以接受
- 吃 CPU 太厉害再调回 10 Hz（`camera.xacro` `<update_rate>`）

### 阶段 5 启动方式

> **无 NVIDIA 显卡的开发机**：只跑终端 A + B。`bot_yolo` 走 TensorRT FP16，硬依赖 NVIDIA GPU + CUDA + TRT，在纯 CPU / AMD GPU 机器上会在 `on_configure` 挂掉。相机话题 / TF / Rviz 图像 / 点云 这 5 项仍然能完整验收（见下方 "阶段 5 验收（无 GPU 裁剪版）"）。

```bash
# 终端 A（仿真，带人）
bash go2_simulation/run.sh --rviz --world small_room_with_person

# 终端 B（BotBrain bringup，同阶段 4）
cd botbrain_ws && source install/setup.bash
ros2 launch bot_bringup bringup.launch.py

# 终端 C（YOLO，仅在有 N 卡 + TensorRT 的机器上运行）
source install/setup.bash
ros2 launch go2_sim_pkg yolo.launch.py
# 或指定权重路径：
# ros2 launch go2_sim_pkg yolo.launch.py pt_path:=/abs/path/yolo11n.pt engine_path:=/abs/path/yolo11n.engine
```

> **依赖**：`bot_yolo` 走的是 TensorRT，需要本机有 NVIDIA GPU + CUDA + TensorRT（ultralytics 在第一次启动时自动从 `.pt` 导出 `.engine`，耗时约 60 s）。若环境没有 GPU，YOLO `on_configure` 会失败——这是真机/仿真一致的行为，不属于阶段 5 的集成缺陷。

### 阶段 5 验收（完整版，需 NVIDIA 显卡）

1. `ros2 topic list | grep front_camera` 能看到 5 个相机话题
2. `ros2 topic hz /front_camera/color/image_raw` 稳定 15 Hz；`ros2 topic echo --once /front_camera/color/camera_info` 里 `frame_id: front_camera_color_optical_frame`
3. `ros2 run tf2_tools view_frames` 树里多出 `base_link → front_camera_link → front_camera_color_optical_frame`
4. Rviz 加一个 Image 显示订 `/front_camera/color/image_raw`：能看到 Gazebo 视角的场景
5. Rviz 加 DepthCloud / PointCloud2 订 `/front_camera/depth/color/points`：能看到前方深度着色点云
6. `ros2 lifecycle list /yolo_node` 10 s 内变成 `active`
7. 把仿真狗开到 `person_standing` 前：
   - `ros2 topic echo /yolo/detections` 能看到 JSON 里含 `"cls": "person"` 的检测
   - Rviz `Image` 订 `/yolo/image` 能看到 BBox + 文字标签

### 阶段 5 验收（无 GPU 裁剪版 — 本机当前采用）

本仓库当前开发机是 AMD GPU，没有 NVIDIA + CUDA + TensorRT 栈，因此**阶段 5 的相机集成部分已完整交付，YOLO 部分留到真机 / 有 N 卡环境再验收**：

- **完成并验收**：上方 1–5 条（相机话题 / TF / Rviz 图像 / 点云）
- **代码已就绪但留到有 GPU 时跑**：第 6、7 条。`launch/yolo.launch.py` 与 `worlds/small_room_with_person.world` 里的 `person_standing` 都保留，换机器 / 上真机就能跑
- **运行建议**：只启终端 A + B，不执行 `ros2 launch go2_sim_pkg yolo.launch.py`。前端 Robot Controls 里 Object Detection 卡片会一直 `unconfigured / not available`，属已知限制，不影响导航 / 定位 / 遥控 / SLAM
- 误执行 YOLO launch 也不会牵连其它节点：`on_configure` 会抛 CUDA/TRT 异常后节点停在 `unconfigured`，Ctrl-C 即可

> 真机（`go2_pkg` + 车载 N 卡）上阶段 5 全部 7 条都能过；`bot_yolo` 源码未被改动，真机行为与升级前完全一致。

### 踩坑：Gazebo 离线环境卡在 spawn_entity

如果终端刷屏：
```
[spawn_entity.py] ERROR: Service /spawn_entity unavailable.
...
waiting for service /controller_manager/load_controller to become available...
```
且 `gzserver` 进程活着但一直没 spawn 机器人，多半是 world 里用了 `<include><uri>model://XXX</uri></include>` 引用了某个本地没有的 Gazebo 在线模型（`~/.gazebo/models/XXX` 不存在），gzserver 会去 `app.gazebosim.org` 拉，国内常常 `Connection reset by peer` 或超时 30–120 s。两种绕法：

1. **用内嵌几何版 world**（本仓库 `small_room_with_person.world` 采用此法）——纯 SDF `<box>/<cylinder>` 搭几何，0 外部依赖
2. **先手动把模型库拉到本地**：`git clone https://github.com/osrf/gazebo_models ~/.gazebo/models`（GitHub 的镜像比 gazebosim 稳），之后可以正常用 `model://person_standing` 等

诊断命令：
```bash
ls ~/.gazebo/models/             # 看看有没有你要的模型
curl -sSI https://app.gazebosim.org  # 能否连通 gazebo DB
ps -ef | grep gzserver           # 还活着就是卡在拉模型
```

## 阶段 6 新增（RTAB-Map SLAM 建图 + 定位）

把前端 Maps 页完整打通。真机 `bot_localization` 的架构是 `realsense.launch.py → rtabmap.launch.py → rtab_manager.launch.py + map_odom.launch.py` 四件套；仿真里相机走 Gazebo、里程计走 CHAMP，所以新增一个仿真专用的 `go2_sim_pkg/launch/rtabmap.launch.py`，只起**剩余两件**（rtabmap + rtab_manager）并把 `use_sim_time` 强制 True、把 depth 话题 relay 到真机命名。

### 与真机的 3 处差异（和它们为什么）

| 项 | 真机 `bot_localization` | 仿真 `go2_sim_pkg` |
|---|---|---|
| depth 话题 | `/front_camera/aligned_depth_to_color/image_raw`（realsense SDK 软对齐到 RGB 内参） | Gazebo 同一 camera 发 `/front_camera/depth/image_rect_raw`，和 RGB 天然同 optical_frame；`topic_tools/relay` 按真机名字镜像一份 |
| `use_sim_time` | 硬编码 False（rtabmap_single_camera.launch.py）| True。仿真 launch 不 include 上游、直接重声明 rtabmap 节点 |
| `map → odom` 来源 | rtabmap | rtabmap（阶段 4 AMCL 停用，见下 BOTBRAIN_RTABMAP 开关）|

### `BOTBRAIN_RTABMAP` 模式开关

为了和阶段 4 的 AMCL / 阶段 5 的 stub_mapping 互斥又不改 `bot_bringup`，用环境变量串通三个 launch：

| 组件 | `BOTBRAIN_RTABMAP` 未设 | `BOTBRAIN_RTABMAP=1` |
|---|---|---|
| `robot_interface.launch.py` 中的 stub_mapping | ✅ 起（Maps 页兜底） | ❌ 不起（让真 rtab_manager 独占 service） |
| `nav_extras.launch.py` 中的 `amcl` + `map_server` | ✅ 起（阶段 4 行为） | ❌ 不起（rtabmap 发 `map→odom`） |
| `lifecycle_manager_navigation` 托管节点列表 | 含 `map_server` + `amcl` + 6×Nav2 | 只含 6×Nav2（Nav2 行为保留） |

### 数据库约定

`rtab_manager.py` 会把 `robot_model` 参数拼成 `<workspace>/src/<robot_model>_pkg/maps/` 作为唯一的 `.db` 存放点（写源码目录而非 install 目录，方便跨 workspace 迁移）。仿真里就是 `botbrain_ws/src/go2_sim_pkg/maps/`。`.gitkeep` 只是占位——建完图以后目录里会出现 `rtabmap_sim.db`、`room1.db` 这类文件。

### 阶段 6 启动方式

```bash
# 终端 A（仿真）
bash go2_simulation/run.sh --rviz  # small_room.world 或 small_room_with_person.world 都行

# 终端 B（BotBrain bringup — 注意环境变量！）
cd botbrain_ws && source install/setup.bash
BOTBRAIN_RTABMAP=1 ros2 launch bot_bringup bringup.launch.py

# 终端 C（RTAB-Map，默认 mapping 模式）
source install/setup.bash
ros2 launch go2_sim_pkg rtabmap.launch.py
# 或指定数据库：
# ros2 launch go2_sim_pkg rtabmap.launch.py database_path:=/abs/path/room1.db
# 或定位模式（Mem/IncrementalMemory=False）：
# ros2 launch go2_sim_pkg rtabmap.launch.py mode:=localization
```

### 前端 Maps 页工作流（和真机完全一致）

1. 新建地图：Maps 页 "New" → 填 `room1.db` → 前端调 `/set_mapping` → rtabmap 切 mapping 模式开始扩图
2. 遥控狗跑全房间 → Rviz 里 RTAB-Map 的 `/rtabmap/grid_map` 实时画（Fixed Frame 保持 `map`）
3. 保存：Maps 页 "Save" → `/save_database` → rtabmap 写盘并切回 localization
4. 加载既有地图：Maps 页 → 选文件 → `/load_database` + `/set_localization`
5. 设默认：`/set_default_map` 写入 `robot_config.yaml` 的 `default_map` 字段

### 阶段 6 验收

1. 终端 B 日志含 `BOTBRAIN_RTABMAP=1 -> skipping stub_mapping` 和 `skipping map_server + amcl`
2. 终端 C 10 s 内：`ros2 lifecycle get /rtab_manager` 返回 `active`
3. `ros2 service list | grep -E "list_db_files|set_mapping|save_database|load_database"` 看到 8 个 service（由 rtab_manager 提供，不是 stub）
4. `ros2 run tf2_tools view_frames` 里 `map → odom` 的 broadcaster 是 `rtabmap`（不是 amcl，不是 static_transform_publisher）
5. Rviz 加 Map 显示订 `/rtabmap/grid_map`：遥控狗走动时占用格图实时扩展
6. `ros2 service call /save_database bot_localization_interfaces/srv/SaveDatabase {}` 返回 success → `ls src/go2_sim_pkg/maps/` 看到 `.db` 文件、体积 >0
7. 前端 Maps 页列出该 `.db`、能 load、能 delete

### 踩坑预期

| 现象 | 原因 | 处理 |
|---|---|---|
| 终端 C 日志卡在 `Configuring: creating RTAB-Map clients...` 超过 30 s | rtabmap 节点还没 advertise `rtabmap/set_mode_localization` 等 Empty service；CHAMP / 相机话题没起齐，rtabmap 在等 sync | 先确认终端 A + B 已稳态、`ros2 topic hz /front_camera/color/image_raw` 稳 15 Hz、`ros2 topic hz /odom` 有值；终端 C 的 TimerAction 已延 8 s，rtab_manager 自己还有 60 s `wait_for_service` 兜底 |
| `ros2 topic hz /rtabmap/grid_map` 常年 0 Hz | approx_sync 拼不上 RGB+Depth+Odom；常见原因是 depth relay 没起或 odom 没发 | `ros2 topic info /front_camera/aligned_depth_to_color/image_raw` 确认有 publisher（应该是 depth_to_aligned_relay）；`ros2 topic echo --once /rtabmap/info` 看 `approx_sync_drop_rate` |
| 同时看到两个 `map → odom` 发布者（amcl 和 rtabmap） | 忘了 `BOTBRAIN_RTABMAP=1` | 重启终端 B，命令前加 `BOTBRAIN_RTABMAP=1` |
| Rviz 里 rtabmap 的 grid 和阶段 4 的 empty_map 叠在一起像糊了 | 两个 Map display 同时订 `/map` 和 `/rtabmap/grid_map` | 关掉订 `/map` 的那个 display（RTAB-Map 模式下 map_server 本就没起，`/map` 理论上也是空的） |

## 下一步

- **阶段 7 候选**：把 AMCL 方案和 RTAB-Map 方案在前端做 UI 级切换；或接入 `slam_toolbox` 作为纯 2D 激光 SLAM 备选
- **真机迁移**：阶段 6 对真机零改动——关掉环境变量就是 AMCL 模式；需要 RTAB-Map 时走 `bot_localization/localization.launch.py`，话题契约和仿真一致

详情见 `learn_doc/go2_sim_接入计划.md`。
