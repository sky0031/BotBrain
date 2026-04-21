## BotBrain ROS2 工作区架构图（`botbrain_ws/`）

> 本文件包含 **项目概览 + 1 张主图（抓重点）+ 2 条调用链路（时序）+ 4 张附图（展开细节）**。如果你的 Markdown 预览没显示图，请启用 Mermaid 支持或用支持 Mermaid 的渲染器查看。

---

### 零、项目概览（这个项目在干嘛？）

**BotBrain** 的核心理念：**“One Brain, any Bot.”** —— 一套统一的“机器人大脑”，通过**可替换的机器人适配层**，适配多款移动机器人（Unitree Go2 / G1 / Tita / 自研机器人 / 仿真 Go2 等）。

`botbrain_ws/` 是这套“大脑”的 **ROS 2 Humble 工作区**，目标是：

- **标准化机器人接入**：任何新机器人只要实现 `{robot_model}_pkg`（里面的 `robot_read_node` + `robot_write_node` + URDF + Nav2 参数），就能接入整套软件栈。
- **提供完整的移动机器人能力闭环**：感知 → 定位建图 → 自主导航 → 速度仲裁 → 底盘执行；同时支持**手柄 / Web / 自然语言 / AI 视觉**等多种控制源并存。
- **工程化部署**：通过 `robot_config.yaml` 集中配置、`bot_state_machine` 管理生命周期、`docker-compose` 分服务部署、`systemd` 开机自启。

一句话概括：**一个机器人无关（robot-agnostic）的移动机器人自主栈脚手架**——换机器人只换“适配层”，上层 SLAM、Nav2、AI、遥控全部复用。

---

### 一、顶层模块视图（分层 + 输入输出）

```mermaid
flowchart TB
  subgraph IN["① 输入层（Inputs）"]
    direction LR
    CFG["robot_config.yaml\n+ cyclonedds_config.xml\n(型号/命名空间/网口/地图/Key)"]
    HUMAN["人类操作\n手柄 / Web 摇杆 / 语音/文字"]
    GOAL["任务输入\nNav2 目标点 / 路径"]
    SENS["机器人传感器\nIMU / Odom / Joint / Camera / LiDAR"]
  end

  subgraph CORE["② 核心大脑（Core & Perception & Planning）"]
    direction TB
    ORCH["Core 编排\nbot_bringup · bot_state_machine · bot_custom_interfaces"]
    MODEL["机器人模型\nbot_description (URDF/XACRO + TF)"]
    LOC["定位/建图\nbot_localization (RTAB-Map SLAM)"]
    NAV["自主导航\nbot_navigation (Nav2)"]
    AI["AI / 感知\nbot_yolo (目标检测)\nbot_rosa (自然语言 → 机器人动作)\nbot_jetson_stats (硬件监控)"]
    BRIDGE["外部接入\nrosbridge_server (WebSocket)\njoystick-bot (手柄)"]
  end

  subgraph ARB["③ 运动仲裁层（Safety Gate）"]
    MUX["twist_mux\n多源 cmd_vel 按优先级+dead_man 仲裁\nzero_vel 兜底"]
  end

  subgraph ADAPT["④ 机器人适配层（Hardware Abstraction）"]
    direction LR
    R1["go2_pkg"]
    R2["g1_pkg"]
    R3["tita_pkg"]
    R4["go2w_pkg / go2_sim_pkg / your_robot_pkg"]
    NODES["每个包都要实现：\nrobot_read_node (sensors→ROS)\nrobot_write_node (cmd_vel→SDK)"]
  end

  subgraph OUT["⑤ 输出层（Outputs）"]
    direction LR
    ROBOT["机器人底盘\n(关节/电机/步态)"]
    TF["TF / map / odom / pose\n(供上层消费)"]
    VIS["可视化 & 遥测\nrviz2 / Web UI / 日志"]
  end

  CFG --> ORCH
  HUMAN --> BRIDGE
  HUMAN --> AI
  GOAL --> NAV
  SENS --> ADAPT

  ORCH --> MODEL
  ORCH --> LOC
  ORCH --> NAV
  ORCH --> AI
  ORCH --> BRIDGE
  ORCH --> ADAPT

  ADAPT -->|odom/imu/joint| LOC
  MODEL --> LOC
  LOC -->|map/pose| NAV
  MODEL --> NAV

  NAV -->|cmd_vel_nav| MUX
  BRIDGE -->|cmd_vel_joy / cmd_vel_nipple| MUX
  AI -->|cmd_vel_rosa| MUX

  MUX -->|cmd_vel_out| ADAPT
  ADAPT --> ROBOT
  ADAPT --> TF
  LOC --> VIS
  NAV --> VIS
  AI --> VIS
```

**读图要点**：

- 竖向分 5 层：**输入 → 核心大脑 → 运动仲裁 → 机器人适配 → 输出**，数据从上往下流，TF/里程计再从下往上回灌给 SLAM 与 Nav2。
- 「机器人适配层」是**唯一需要针对不同机器人重写**的部分；其余模块对所有机器人复用。
- 「twist_mux」是**所有运动指令的必经安全闸门**：手柄、Web、Nav2、ROSA、兜底零速都在这里按优先级与 dead_man 仲裁，最终只有一路 `cmd_vel_out` 到达底盘。

---

### 二、模块清单（按职责归类）

| 层 | 包 / 组件 | 职责 | 关键输入 | 关键输出 |
|---|---|---|---|---|
| 配置 | `robot_config.yaml` | 机器人型号、命名空间、网口、默认地图、OpenAI Key | — | 被各 launch 读取 |
| 配置 | `cyclonedds_config.xml` | DDS/网络配置（多机通信） | — | 环境变量注入 |
| Core | `bot_bringup` | 总启动器、速度仲裁、rosbridge、手柄集成 | 配置、子 launch | 一套就绪的节点图 |
| Core | `bot_state_machine` | 生命周期编排（configure/activate/降级） | JSON 依赖描述 | 管控其余节点生命周期 |
| Core | `bot_custom_interfaces` | 自定义 msg/srv/action | — | 被其它包依赖 |
| 模型 | `bot_description` | URDF/XACRO + `robot_state_publisher` | `{robot_model}_pkg/xacro` | 静态 TF 树 |
| 定位 | `bot_localization` | RTAB-Map SLAM（单/双相机、激光） | odom + 相机/激光 + TF | `map`、`map→odom` TF、`localization_pose` |
| 导航 | `bot_navigation` | Nav2（planner/controller/bt/waypoint） | map + odom + `nav2_params.yaml` | `cmd_vel_nav`、action 反馈 |
| 运动仲裁 | `twist_mux` (in `bot_bringup`) | 多源 `cmd_vel` 优先级仲裁 + dead_man 锁 | joy / web / nav / rosa / zero | `cmd_vel_out` |
| 外部接入 | `rosbridge_server` | WebSocket ↔ ROS 2，对接前端 | WS 消息 | `cmd_vel_nipple` 等 |
| 外部接入 | `joystick-bot` | 手柄遥控 + dead_man | /joy | `cmd_vel_joy`、`dead_man_switch` |
| AI/感知 | `bot_yolo` | YOLOv8/v11 目标检测（TensorRT） | 相机图像 | 检测框、类别、跟踪 |
| AI/感知 | `bot_rosa` | ROSA：自然语言 → 机器人工具调用 | 文字/语音 + OpenAI | 任务指令 / `cmd_vel_rosa` |
| 监控 | `bot_jetson_stats` | Jetson CPU/GPU/温度/功耗监控 | tegrastats | 监控话题 |
| 适配层 | `go2_pkg` | Unitree Go2 四足适配 | Unitree ROS2 话题 | 标准化 odom/imu/joint；接收 `cmd_vel_out` |
| 适配层 | `g1_pkg` | Unitree G1 人形适配 | 同上 | 同上 |
| 适配层 | `tita_pkg` | Tita 双轮足适配 | Tita SDK | 同上 |
| 适配层 | `go2w_pkg` | Go2-W（轮式版）适配 | — | 同上 |
| 适配层 | `go2_sim_pkg` | Go2 仿真接入 | 仿真器话题 | 同上 |
| 适配层 | `your_robot_pkg` | 自研机器人模板（按规范补齐即可） | — | 同上 |

---

### 三、顶层输入 / 输出一览

**输入（Inputs）**

1. **配置输入**：`robot_config.yaml`（选机器人/命名空间/网口/地图）、`cyclonedds_config.xml`（DDS/网络）。
2. **人机输入**：游戏手柄（`joystick-bot`）、Web 前端（虚拟摇杆/按钮，通过 `rosbridge_server`）、自然语言（`bot_rosa` + OpenAI）。
3. **任务输入**：Nav2 目标点 / 路径（`NavigateToPose`、`FollowWaypoints` 等 action）、上层业务脚本。
4. **机器人传感器**：`odom`、`imu`、`joint_states`、`battery`、RGB-D 相机、LiDAR —— 由 `{robot_model}_pkg/robot_read_node` 统一成标准话题。

**输出（Outputs）**

1. **运动指令**：`cmd_vel_out`（经 `twist_mux` 仲裁后唯一出口）→ `robot_write_node` → 机器人 SDK/关节。
2. **世界认知**：TF 树（`map → odom → base_link`）、`map` 栅格图、`localization_pose`、代价地图、全局/局部路径。
3. **感知结果**：YOLO 检测、深度 → 激光、障碍物层。
4. **遥测/可视化**：rviz2、Web UI、日志、Jetson 监控。

---

### 主图：只画“主线闭环”

```mermaid
flowchart TB
  RC["robot_config.yaml\n(机器人型号/命名空间/网络/默认地图/可选Key)"] --> CORE["Core 编排\nbot_bringup + bot_state_machine\n(启动顺序/生命周期/降级)"]

  CORE --> DESC["bot_description / TF\nrobot_state_publisher"]
  CORE --> ADAPT["机器人适配层 {robot_model}_pkg\nrobot_read_node + robot_write_node"]
  CORE --> LOC["定位/建图 bot_localization\n(RTAB-Map 等)"]
  CORE --> NAV["自主导航 bot_navigation (Nav2)"]
  CORE --> MUX["速度仲裁 twist_mux\n(优先级 + deadman + zero)"]
  CORE --> BRIDGE["外部接入 rosbridge_server\n(WebSocket ↔ ROS2)"]
  CORE --> AI["AI/感知/监控\n(bot_rosa/bot_yolo/bot_jetson_stats)"]

  ADAPT --> LOC
  DESC --> LOC
  LOC --> NAV
  DESC --> NAV

  NAV -->|cmd_vel_nav| MUX
  AI -->|cmd_vel_rosa/任务| MUX
  BRIDGE -->|web cmd_vel| MUX
  MUX -->|cmd_vel_out| ADAPT
```

---

### 调用链路（时序：谁在什么时候调用谁）

下面两条链路把「静态架构图」串成**时间顺序**：一条是**系统起来**时各 launch/节点的先后关系；一条是**点一次导航目标**时从上层到速度再到底盘的路径。

#### 链路 1：系统启动（读配置 → bringup 串子 launch → 硬件与速度仲裁就绪）

```mermaid
sequenceDiagram
    autonumber
    participant RC as robot_config.yaml
    participant SM as "bot_state_machine（可选）"
    participant BU as "bot_bringup bringup.launch"
    participant DESC as bot_description
    participant RIF as "{robot_model}_pkg robot_interface"
    participant MUX as twist_mux + zero_vel
    participant IO as joystick / rosbridge

    RC->>BU: 读取 robot_model / robot_name 等
    RC->>SM: 读取命名空间等（若启用状态机）

    opt 使用状态机编排时
        SM->>SM: 按 config/*.json 做 configure/activate
    end

    BU->>DESC: Include description.launch.py
    BU->>RIF: Include robot_interface.launch.py
    BU->>MUX: Include twist_mux.launch.py
    BU->>IO: joystick + rosbridge

    Note over DESC,RIF: 描述与读节点为定位/导航提供 TF、里程计等输入
    Note over MUX,IO: dead_man / cmd_vel_* 源就绪后，cmd_vel_out 才可被写节点消费
```

#### 链路 2：一次「导航到点」（UI / CLI → Nav2 → cmd_vel_nav → twist_mux → cmd_vel_out → 底盘）

```mermaid
sequenceDiagram
    autonumber
    participant Client as "客户端 rviz2/cli/Web"
    participant BT as "Nav2 bt_navigator"
    participant CTRL as controller_server
    participant TM as twist_mux
    participant W as robot_write_node

    Client->>BT: NavigateToPose（action goal）
    BT->>CTRL: 局部跟踪 / 避障决策
    CTRL->>TM: 发布 cmd_vel_nav（带命名空间）

    Note over TM: 与 joy/nipple/rosa/zero 按优先级 + dead_man 仲裁

    TM->>W: cmd_vel_out
    W->>W: 转换为机器人 SDK / 话题并执行
    W-->>Client: 反馈经 TF、odom、action status（异步）
```

---

### 附图 A：Core 编排（启动与生命周期）

```mermaid
flowchart TB
  subgraph WS["Workspace 输入"]
    RC["robot_config.yaml\n- robot_model\n- robot_name(namespace)\n- network_interface\n- default_map\n- openai_api_key(可选)"]
    DDS["cyclonedds_config.xml\nDDS/网络配置"]
  end

  subgraph CORE["Core 编排层"]
    BRINGUP["bot_bringup\nbringup.launch.py\n- description\n- {robot_model}_pkg/robot_interface\n- twist_mux\n- joystick\n- rosbridge_server"]
    SM["bot_state_machine\nstate_machine.launch.py\n- 生命周期编排\n- 依赖/顺序(JSON)\n- 降级: autonomous → teleop"]
  end

  RC --> BRINGUP
  RC --> SM
  DDS -.影响.-> BRINGUP

  SM -.管理/监控生命周期.-> BRINGUP
```

---

### 附图 B：定位/建图（`bot_localization`）

```mermaid
flowchart TB
  subgraph ROBOT["机器人适配层（数据来源）"]
    RREAD["robot_read_node(生命周期)\n发布: odom/imu/joint_states/battery..."]
    RCFG["{robot_model}_pkg/config/\n- camera_config.yaml\n- 其他传感器参数"]
  end

  subgraph TF["模型/TF"]
    DESC["bot_description\ndescription.launch.py\nrobot_state_publisher\n静态TF: interface_link → botbrain_base"]
  end

  subgraph LOCALIZATION["定位/建图：bot_localization (RTAB-Map)"]
    LOC["localization.launch.py\nrealsense + rtabmap + manager + map_odom"]
    RS["realsense.launch.py\n按 camera_config.yaml 动态起前/后相机\ndepth→laserscan + 静态TF"]
    RTAB["rtabmap*.launch.py\n单相机/双相机/激光(如 g1)\n输出: grid_map/localization_pose"]
    MOD["map_odom / TF 链路\nmap → odom → base_link"]
  end

  RCFG --> RS
  RREAD --> LOC
  DESC --> LOC

  LOC --> RS
  LOC --> RTAB
  LOC --> MOD
```

---

### 附图 C：自主导航（`bot_navigation` + Nav2）

```mermaid
flowchart TB
  subgraph ROBOT["机器人适配层（数据来源）"]
    RREAD["robot_read_node(生命周期)\n发布: odom/imu/joint_states/battery..."]
    RCFG["{robot_model}_pkg/config/\n- nav2_params.yaml"]
  end

  subgraph TF["模型/TF"]
    DESC["bot_description\nrobot_state_publisher"]
  end

  subgraph LOCALIZATION["定位输出"]
    LOCOUT["bot_localization\n输出: map/odom/pose 等"]
  end

  subgraph NAVIGATION["自主导航：bot_navigation (Nav2)"]
    NAV["navigation.launch.py\n= nav_utils + nav2"]
    NAV2["nav2.launch.py\nplanner/controller/behavior/bt/waypoint...\n读取 nav2_params.yaml\n(可根据后相机注入 costmap layer)"]
    NAVUTIL["nav2_utils(生命周期)\n提供取消目标等服务接口"]
  end

  RCFG --> NAV2
  RREAD --> NAV2
  DESC --> NAV2
  LOCOUT --> NAV2

  NAV --> NAV2
  NAV --> NAVUTIL
```

---

### 附图 D：速度仲裁（`twist_mux` 与多源控制）

```mermaid
flowchart TB
  subgraph CMD["运动控制：twist_mux（bot_bringup/config/twist_mux.yaml）"]
    ZVEL["zero_vel_publisher\n发布 cmd_vel_zero(安全底线)"]
    MUX["twist_mux\n输入: joy/web/nav/rosa/zero\n锁: dead_man_switch\n输出: cmd_vel_out"]
  end

  subgraph IO["人机控制 / 外部接入"]
    JOY["joystick-bot\n发布 cmd_vel_joy + dead_man_switch"]
    RB["rosbridge_server\nWebSocket ↔ ROS2"]
    WEBJOY["Web 虚拟摇杆\n(经 rosbridge)\n发布 cmd_vel_nipple"]
  end

  subgraph NAVIGATION["自主导航输出"]
    NAV2OUT["Nav2\n发布 cmd_vel_nav"]
  end

  subgraph AI_MON["AI / 监控（可选控制源）"]
    ROSA["bot_rosa\n输出 cmd_vel_rosa/任务指令"]
  end

  ZVEL --> MUX
  JOY --> MUX
  RB --> WEBJOY
  WEBJOY --> MUX
  NAV2OUT --> MUX
  ROSA --> MUX
```

