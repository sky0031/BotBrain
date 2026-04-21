#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""
nav_extras.launch.py for go2_sim_pkg.

Stage-3 / Stage-4 Nav2 补丁层。bot_navigation/launch/nav2.launch.py 上游缺：

  1) `map_server`：没有静态地图，全局 costmap 的 `static_layer` 无数据。
  2) `amcl`（阶段 4）：上游根本没起，所以 map→odom TF 没来源。
  3) `lifecycle_manager`：nav2.launch.py 里是注释掉的，意味着
     controller_server / planner_server / behavior_server / bt_navigator /
     smoother_server / waypoint_follower 永远停在 unconfigured 态。

这里按"只在仿真侧加，不动 bot_navigation"的原则，新增一个独立的
lifecycle_manager（名字和上游注释掉那行一致，便于未来 merge），把
map_server + amcl 也纳入 autostart 名单。

bot_bringup 的启动顺序是：robot_interface → navigation → ...。
nav_extras 会由 robot_interface.launch.py include，所以在 Nav2 节点创建
之前 lifecycle_manager 就已上线，autostart 能正常跑通。

阶段 4：AMCL 激活后会发布 `map → odom` TF，替换阶段 3 的静态 TF。
"""
import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node
from launch_ros.descriptions import ParameterFile
from nav2_common.launch import ReplaceString, RewrittenYaml
import yaml


def _load_robot_config(launch_dir: str) -> dict:
    workspace_dir = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.dirname(launch_dir)))))
    config_file = os.path.join(workspace_dir, 'robot_config.yaml')
    with open(config_file, 'r') as f:
        return yaml.safe_load(f)['robot_configuration']


def _rtabmap_mode_on() -> bool:
    """Stage 6: match robot_interface.launch.py's BOTBRAIN_RTABMAP switch.

    When on, rtabmap owns `map -> odom` TF, so we must NOT start AMCL (it
    would publish a conflicting `map -> odom`). map_server is also skipped
    because the static pgm map is irrelevant while SLAM is running.
    """
    return os.environ.get('BOTBRAIN_RTABMAP', '').strip() in ('1', 'true', 'True', 'TRUE')


def generate_launch_description():
    launch_dir = os.path.dirname(os.path.abspath(__file__))
    config = _load_robot_config(launch_dir)
    rtabmap_mode = _rtabmap_mode_on()

    robot_model = config['robot_model']
    robot_name = config.get('robot_name', '') or ''
    prefix = f'{robot_name}/' if robot_name else ''

    pkg_share = get_package_share_directory(f'{robot_model}_pkg')
    params_file = os.path.join(pkg_share, 'config', 'nav2_params.yaml')

    params_file = ReplaceString(
        source_file=params_file,
        replacements={'<prefix>': prefix})
    params_file = ReplaceString(
        source_file=params_file,
        replacements={'<back_obstacle_layer>': ''})

    use_sim_time = True
    autostart = True

    configured_params = ParameterFile(
        RewrittenYaml(
            source_file=params_file,
            root_key='',
            param_rewrites={
                'use_sim_time': str(use_sim_time),
                'autostart': str(autostart),
            },
            convert_types=True,
        ),
        allow_substs=True,
    )

    # Must match the order & names used by bot_navigation/launch/nav2.launch.py,
    # plus map_server + amcl (which we own here). Order matters: map_server and
    # amcl should be configured BEFORE costmap layers read them.
    #
    # Stage 6 (BOTBRAIN_RTABMAP=1): rtabmap owns map->odom and grid_map, so
    # drop map_server + amcl from the lifecycle manager to avoid conflicts.
    if rtabmap_mode:
        lifecycle_nodes = [
            'controller_server',
            'smoother_server',
            'planner_server',
            'behavior_server',
            'bt_navigator',
            'waypoint_follower',
        ]
    else:
        lifecycle_nodes = [
            'map_server',
            'amcl',
            'controller_server',
            'smoother_server',
            'planner_server',
            'behavior_server',
            'bt_navigator',
            'waypoint_follower',
        ]

    map_server = Node(
        package='nav2_map_server',
        executable='map_server',
        name='map_server',
        namespace=robot_name,
        output='screen',
        parameters=[configured_params],
        remappings=[('/tf', '/tf'), ('/tf_static', '/tf_static')],
    )

    # AMCL owns the `map -> odom` TF once localized. Until a 2D Pose Estimate
    # is provided via Rviz (or `set_initial_pose` is used, as configured in
    # nav2_params.yaml), the initial pose is (0, 0, 0) — matching the
    # simulator's default spawn location.
    amcl = Node(
        package='nav2_amcl',
        executable='amcl',
        name='amcl',
        namespace=robot_name,
        output='screen',
        parameters=[configured_params],
        remappings=[('/tf', '/tf'), ('/tf_static', '/tf_static')],
    )

    lifecycle_manager = Node(
        package='nav2_lifecycle_manager',
        executable='lifecycle_manager',
        name='lifecycle_manager_navigation',
        namespace=robot_name,
        output='screen',
        parameters=[{
            'use_sim_time': use_sim_time,
            'autostart': autostart,
            'node_names': lifecycle_nodes,
            'bond_timeout': 0.0,
        }],
    )

    actions = [lifecycle_manager]
    if not rtabmap_mode:
        actions.insert(0, map_server)
        actions.insert(1, amcl)
    else:
        print('[go2_sim_pkg] BOTBRAIN_RTABMAP=1 -> skipping map_server + amcl '
              '(rtabmap will publish map->odom).')

    return LaunchDescription(actions)
