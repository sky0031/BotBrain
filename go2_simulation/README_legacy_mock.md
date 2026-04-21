## Go2 Simulation（接入 BotBrain 的最小仿真）

这个目录提供一个**最小可用的 Go2 仿真适配包**：`go2_sim_pkg`。

它不依赖 Gazebo / Isaac 等大型仿真器（仓库当前也没有相关依赖），而是用一个 ROS2 Lifecycle 节点实现：
- **订阅**：`cmd_vel_out`（来自 `twist_mux` 的最终速度）
- **发布**：`odom`、`imu/data`、`joint_states`、以及 TF `odom -> base_link`

这样 `botbrain_ws` 的 `bot_bringup` / `bot_navigation` / `twist_mux` 可以直接控制“仿真机器人”跑通端到端链路。

### 如何启用（推荐：Docker 方式）

1) 在 `botbrain_ws/robot_config.yaml` 里设置：

```yaml
robot_configuration:
  robot_name: "sim"
  robot_model: "go2_sim"
  description_file_type: "urdf"
  network_interface: "lo"
```

2) 启动（跟原来一样）：

```bash
docker compose up -d bringup localization navigation state_machine
```

> `docker-compose.yaml` 已将 `go2_simulation/go2_sim_pkg` 挂载到 `/botbrain_ws/src/go2_sim_pkg`，并加入 builder 的构建列表。

### 手工（非 Docker）启用

如果你在宿主机直接 `colcon build`：
- 把 `go2_simulation/go2_sim_pkg` 放到 `botbrain_ws/src/` 下（或用软链接）
- 然后 `colcon build && source install/setup.bash`

