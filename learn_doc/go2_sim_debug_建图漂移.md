# Go2 Sim 建图漂移 Debug 记录

> 背景：在 Gazebo 里跑 BotBrain Stage 6（RTAB-Map SLAM）建图时，发现地图上的墙会"跟着狗一起移动"，遥控前进甚至会导致墙反方向漂移。本文记录完整的排查过程、根因分析和最终修复。
>
> 适用范围：**仅 Gazebo 仿真**。真机 Go2 无此问题，修复全部做在 sim-only 路径上。

---

## 1. 现象

用户在 Gazebo `small_room_with_person` 世界跑：

```bash
bash run.sh --rviz --world small_room_with_person
ros2 launch go2_sim_pkg rtabmap.launch.py mode:=mapping
```

观察到的 rviz 异常（按出现顺序）：

| # | 症状 | 用户原话 |
|---|---|---|
| S1 | 旋转时面前的墙漂到侧面，然后面前重新长出新墙 | "控制机器狗旋转的时候，刚开始面对的墙会变到机器狗的侧面" |
| S2 | 直走时墙缓慢向狗推进 | "墙一直在往前面推进" |
| S3 | 狗身边有一圈 ~0.5m 的红色小框，随狗移动 | "红色激光雷达数据，有一个明显的红框是随着机器人的移动在移动的" |
| S4 | 激光 10m 外出现一圈假墙 | "他把能照到的最远处当做了墙" |
| S5 | 狗顶到墙不动，地图还在往前更新 | "机器人顶到墙了没动，但地图还在一直往前面更新" |
| S6 | 网页遥控前进，地图反而朝后退 | "控制前进然后地图显示一直在倒退" |

---

## 2. 最终诊断：四个 Bug 叠加

一个表象"墙跟着狗跑"，根因是四个独立问题相互掩盖。每修好一个就会暴露下一个。

```
           最终现象：地图随狗漂移
                     │
      ┌──────────────┼──────────────┐
      │                             │
   odom 不对                    scan 有脏数据
      │                             │
  ┌───┼───┐                     ┌───┼───┐
  │   │   │                     │       │
Bug1 Bug3 Bug4                 Bug2    (…)
```

- **Bug 1**：CHAMP `state_estimation_node` 在 Gazebo 里 translation 永远为 0
- **Bug 2**：激光自遮挡 + max-range 伪墙
- **Bug 3**（修 Bug 1 后才暴露）：开环积分 `/cmd_vel` 没有反馈，狗被挡住时假装前进
- **Bug 4**（改用 Gazebo 真值后才暴露）：p3d 插件发的 twist 在世界系，EKF 按 body 系解读

---

## 3. 逐个分析

### Bug 1：CHAMP 状态估计同步失败

**定位文件**：`champ/champ_base/src/state_estimation_node.cpp`

CHAMP 的腿部运动学需要同时拿到：

- `/joint_states`（所有关节角）
- `/foot_contacts`（哪几只脚踩在地上）

它用 `message_filters::Synchronizer<ExactTime>` 做时间戳严格对齐。

**问题**：Gazebo 里这两个 topic 由不同插件发出：

| topic | 发布方 | 时钟 |
|---|---|---|
| `/joint_states` | `ros2_control` 的 `joint_state_broadcaster` | Gazebo 仿真时钟 |
| `/foot_contacts` | `champ_gazebo/contact_sensor` 插件 | 插件内部独立采样 |

两边 stamp 永远差几纳秒到几毫秒，`ExactTime` 从不触发 → 腿运动学从不计算 → `/odom/raw` 的 `twist.linear` 恒为 0。

**表现**：狗能转头（IMU yaw 单独进 EKF）但永远"不前进"，走几步后扫到的墙离狗越来越近 → **墙朝狗挪**。

**真机为何没事**：Go2 SDK 用同一个循环一起发两个 topic，stamp 相同，同步能成功。

---

### Bug 2：激光自遮挡 + max-range 伪墙

**定位文件**：`go2_description/xacro/laser.xacro` + Gazebo `libgazebo_ros_ray_sensor.so`

两个独立问题叠加在一起：

#### 2a. 自遮挡

Go2 前腰那颗激光安装高度偏低，在 360° 扫描时有 **128/258 条射线打在狗自己的髋/大腿/小腿**上。这些射线返回 `range < range_min`，Gazebo 把它们填成 `0.0` 而不是 `inf`。

#### 2b. Max-range 伪墙

激光射出去没打到任何东西时，按标准应该返回 `inf` 或标记无效。但 Gazebo 的 ray sensor 把没命中的射线**硬填成 `max_range = 10.0`**，让 RTAB-Map 以为那里就是一堵墙。

**RTAB-Map 的反应**：
- 0.0 距离 → 狗脚下一圈障碍物（S3 的红框）
- 10.0 距离 → 10m 处一圈完整的圆形墙（S4 的假墙）
- 这些"障碍物"相对狗位置固定 → 跟着狗一起在 map 里滑动

**真机 rplidar 为何没事**：硬件/驱动层就过滤了近距回波，没打到的返回 `inf`。

---

### Bug 3：开环积分 `/cmd_vel` 没有反馈

**引入原因**：为了绕开 Bug 1 不改 CHAMP 源码，我们写了一个 `sim_cmd_vel_odom.py` 节点，订阅 `/cmd_vel` 按 `x += vx * dt, y += vy * dt, θ += wz * dt` 积分出假 odom 喂给 EKF。

**空地测试通过**。一碰到障碍物就翻车：

1. 狗撞墙，物理引擎把它卡住不动
2. 用户（或 Nav2）不知道，继续发 `/cmd_vel = 0.3 m/s forward`
3. 我们的积分器照样 `x += 0.3 * 0.02 = 0.006m`，一秒累加 30cm
4. EKF 相信了，`/odom` 持续前进
5. RTAB-Map 以为狗前进了，把当前激光扫到的"墙"画在前方更远处
6. **狗在原地抖，地图无限延长**（就是 S5）

根本问题：**开环 = 没反馈 = 只相信"我发出去的命令"，不看"世界实际发生了什么"**。

---

### Bug 4：p3d 插件的 twist 坐标系错位

**触发原因**：Bug 3 暴露后，决定弃用开环积分，改用 Gazebo 的 ground truth（`libgazebo_ros_p3d.so` 插件已经在 `gazebo.xacro` 里配好了，发布 `/odom/ground_truth`）。

查了 `gazebo_plugins/src/gazebo_ros_p3d.cpp` 源码：

```cpp
// p3d 核心逻辑
ignition::math::Vector3d vpos = link_->WorldLinearVel();   // ← 世界系!
ignition::math::Vector3d veul = link_->WorldAngularVel();  // ← 世界系!

// frame_name == "world" 时，下面这段不执行
if (reference_link_) {
  vpos = frame_pose.Rot().RotateVector(vpos - frame_vpos);
  veul = frame_pose.Rot().RotateVector(veul - frame_veul);
}

pose_msg.twist.twist.linear.x = vpos.X();  // 世界系 vx 直接填进 ROS 消息
```

**核心矛盾**：

| 层 | 约定 |
|---|---|
| Gazebo p3d | twist 在 world 系 |
| ROS `nav_msgs/Odometry` 约定 | twist 在 `child_frame_id`（body 系）|
| `robot_localization` EKF | 按 body 系解读 twist |

**后果**：狗在世界里朝 -x 方向出生（`small_room_with_person` 里恰好就是这个朝向），按"前进" = body +x = world -x → p3d 发 `linear.x = -0.3` → EKF 读成"body vx = -0.3" = **后退** → 地图朝后漂（就是 S6）。

---

## 4. 修复方案

### 4.1 总体思路

**不改 CHAMP、不改 gazebo_plugins 源码**，只在 sim-only 路径上加若干 bridge/filter 节点绕过去。真机代码路径完全不受影响。

### 4.2 改动清单

| 文件 | 性质 | 改动说明 |
|---|---|---|
| `go2_description/xacro/camera.xacro` | 改 | 相机 topic 用绝对路径 remap，让 RTAB-Map 能收到 RGB-D（Stage 6 前期修的，不属于本次漂移 bug）|
| `go2_description/xacro/gazebo.xacro` | 改 | p3d 插件频率 `10Hz → 50Hz`（匹配 EKF），`gaussian_noise = 0`（仿真真值不加噪声）|
| `go2_sim_pkg/scripts/scan_filter.py` | 新增 | `/scan → /scan_filtered`，把 `<0.5m`（自遮挡）和 `>9.5m`（max-range 伪墙）的读数换成 `inf`。修 **Bug 2**|
| `go2_sim_pkg/scripts/sim_cmd_vel_odom.py` | 重写 | 从"开环积分 `/cmd_vel`"改成"桥接 `/odom/ground_truth` 并做 world→body 旋转"。修 **Bug 1 + Bug 3 + Bug 4**|
| `champ_base/config/ekf/footprint_to_odom.yaml` | 改 | `odom0` 指向 `/odom/cmd_vel_raw`（上面 bridge 的输出），只读 twist 列 |
| `go2_sim_pkg/launch/rtabmap.launch.py` | 改 | 订阅 `/scan_filtered` 替代 `/scan`；`Grid/RangeMax = 9.5` |
| `go2_sim_pkg/launch/robot_interface.launch.py` | 改 | 串起 bridge + scan_filter + 原 stub/TF |
| `go2_sim_pkg/CMakeLists.txt` | 改 | 把 `scan_filter.py` 加入 `install(PROGRAMS ...)` |

### 4.3 修复后的 odom 路径

```
  Gazebo libgazebo_ros_p3d.so
         (50 Hz, 世界系位姿 + 世界系 twist)
              │
              ▼
     /odom/ground_truth
     frame_id = world
     child    = base_link
              │
              ▼
  ┌──────────────────────────────────────┐
  │  sim_cmd_vel_odom.py (sim-only shim) │
  │                                      │
  │  1. frame_id  world → odom           │
  │  2. child     base_link → base_footprint │
  │  3. twist 按 yaw 旋转：              │
  │     vx_b =  cos(yaw)*vx_w + sin(yaw)*vy_w │
  │     vy_b = -sin(yaw)*vx_w + cos(yaw)*vy_w │
  │  4. wz 平地上 world/body 等价，透传  │
  └──────────────────────────────────────┘
              │
              ▼
     /odom/cmd_vel_raw
     (frame = odom, child = base_footprint)
              │
              ▼
  footprint_to_odom_ekf  (odom0_config 只用 vx/vy/vyaw)
              │
              ▼
     /odom  +  TF: odom → base_footprint
              │
              ▼
        RTAB-Map, Nav2 ...
```

### 4.4 修复后的 scan 路径

```
  Gazebo libgazebo_ros_ray_sensor.so
         (返回 0.0 = 自遮挡, 10.0 = 没打到)
              │
              ▼
     /scan (raw)
              │
              ▼
  ┌────────────────────────────────────┐
  │  scan_filter.py                    │
  │    range < 0.5m    → inf           │
  │    range > 9.5m    → inf           │
  │    nan             → inf           │
  └────────────────────────────────────┘
              │
              ▼
     /scan_filtered  →  RTAB-Map
```

---

## 5. 为什么这些修改都是 sim-only

| 组件 | 真机路径 | 仿真路径 |
|---|---|---|
| odom 源 | CHAMP `state_estimation_node` → `/odom/raw` | Gazebo p3d → `sim_cmd_vel_odom.py` bridge → `/odom/cmd_vel_raw` |
| 激光 | rplidar 驱动（硬件已过滤）→ `/scan` | Gazebo ray sensor → `scan_filter.py` → `/scan_filtered` |
| 相机 topic 命名 | 真实 realsense2 驱动自动命名 | `camera.xacro` 手工 remap |

真机走 `ros2 launch bot_bringup bringup.launch.py`，完全不经过 `go2_sim_pkg`，所以这次所有改动都不会影响硬件行为。`champ_base/config/ekf/footprint_to_odom.yaml` 的 `odom0` 改成 `/odom/cmd_vel_raw` 会影响真机，但真机跑的是独立的 EKF 配置（`bot_localization`），champ_base 的 EKF 只在仿真被加载。

---

## 6. 关键教训

1. **ExactTime 同步在跨插件场景下几乎必坏**，能用 `ApproximateTime` 就别用 `ExactTime`。这是 CHAMP 上游的隐性 bug，暴露在 Gazebo 里。
2. **开环积分 `/cmd_vel` 作为 odom 源是反模式**。当物理反馈不可用时，宁可用 SLAM 的 ICP odometry / 视觉里程计 / Gazebo 真值，也不要假装"我命令了所以就发生了"。
3. **ROS TF / Odometry 约定要严格区分 frame**：
   - `header.frame_id` = 谁在观察
   - `child_frame_id` = 在观察谁
   - `twist` 在 `child_frame_id` 下表达
   - `pose` 在 `header.frame_id` 下表达
   - Gazebo p3d 插件违反了这个约定（twist 在 world 系），不修会坑一片。
4. **Gazebo ray sensor 的 0/max_range 填充**是众所周知的坑，做 SLAM 前务必加 scan_filter。
5. **多 bug 叠加的故障现象往往看起来像一个**。这次"墙跟着狗跑"实际上是 4 个 bug 的合成效果，要靠"观察哪个症状先消失"一个个剥洋葱。

---

## 7. 排查命令速查

调试时用到的关键命令，留作以后复用：

```bash
# 1. 看 odom 是否真的在发
ros2 topic hz /odom
ros2 topic hz /odom/ground_truth
ros2 topic hz /odom/cmd_vel_raw

# 2. 检查 odom 的 frame_id / child_frame_id / twist 方向
ros2 topic echo /odom/cmd_vel_raw --once
ros2 topic echo /odom --once

# 3. 狗静止时，twist 应该全 0；前进时 body vx > 0 且与 yaw 无关
ros2 topic echo /odom/cmd_vel_raw | grep -A5 linear

# 4. 看 TF 链是否完整
ros2 run tf2_tools view_frames
ros2 run tf2_ros tf2_echo map odom
ros2 run tf2_ros tf2_echo odom base_footprint

# 5. 看激光原始数据里有多少个 0 / max_range / nan
ros2 topic echo /scan --once | python3 -c "
import sys, yaml
msg = yaml.safe_load(sys.stdin)
rs = msg['ranges']
zero = sum(1 for r in rs if r == 0.0)
maxed = sum(1 for r in rs if r >= msg['range_max'] - 1e-3)
nan = sum(1 for r in rs if r != r)
finite = len(rs) - zero - maxed - nan
print(f'total={len(rs)} zero={zero} max={maxed} nan={nan} finite={finite}')
"

# 6. 看 rtabmap 是不是真的在收 odom + scan
ros2 topic echo /rtabmap/info --field refId --once
```

---

## 8. 相关文件索引

- 仿真启动入口：`go2_sim_pkg/launch/robot_interface.launch.py`
- 建图启动：`go2_sim_pkg/launch/rtabmap.launch.py`
- Ground truth bridge：`go2_sim_pkg/scripts/sim_cmd_vel_odom.py`
- 激光过滤：`go2_sim_pkg/scripts/scan_filter.py`
- EKF 配置：`champ/champ_base/config/ekf/footprint_to_odom.yaml`
- Gazebo 传感器定义：`go2_description/xacro/{camera,laser,gazebo}.xacro`
- 启动手册：`learn_doc/go2_sim_启动手册.md`
- 接入计划：`learn_doc/go2_sim_接入计划.md`
