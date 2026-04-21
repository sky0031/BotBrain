#!/usr/bin/env python3
"""
yolo.launch.py for go2_sim_pkg.

Thin convenience wrapper around bot_yolo/launch/yolo.launch.py for the Gazebo
simulation, so that Stage 5 can be verified end-to-end from a single terminal:

    ros2 launch go2_sim_pkg yolo.launch.py

Differences vs. bot_yolo/yolo.launch.py
    1. Model weights default to $HOME/.cache/ultralytics/... instead of
       /root/... because the simulation runs under the logged-in user, not root.
       Override with:
           ros2 launch go2_sim_pkg yolo.launch.py pt_path:=/path/to.pt \
                                                  engine_path:=/path/to.engine
    2. `autostart:=true` (default) drives the yolo_node through
       unconfigured -> inactive -> active automatically, mirroring what
       bot_state_machine does on the real robot. Set `autostart:=false` to
       keep the node in `unconfigured` and exercise the state-machine flow
       from the web UI instead.
    3. `use_sim_time` defaults to `true`.

Topic contract (must match the camera sensor in go2_description/xacro/camera.xacro):
    subscribes: /front_camera/color/image_raw       (RGB from Gazebo)
    publishes : /yolo/image, /yolo/image_compressed, /yolo/detections
"""

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    EmitEvent,
    IncludeLaunchDescription,
    LogInfo,
    RegisterEventHandler,
    TimerAction,
)
from launch.conditions import IfCondition
from launch.events import matches_action
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import LifecycleNode
from launch_ros.event_handlers import OnStateTransition
from launch_ros.events.lifecycle import ChangeState
from launch_ros.substitutions import FindPackageShare
from lifecycle_msgs.msg import Transition


def generate_launch_description():
    home = os.environ.get('HOME', '/root')
    default_pt     = os.path.join(home, '.cache', 'ultralytics', 'yolo11n.pt')
    default_engine = os.path.join(home, '.cache', 'ultralytics', 'yolo11n.engine')

    pt_arg      = DeclareLaunchArgument('pt_path',     default_value=default_pt)
    engine_arg  = DeclareLaunchArgument('engine_path', default_value=default_engine)
    autostart   = DeclareLaunchArgument('autostart',   default_value='true')
    use_sim     = DeclareLaunchArgument('use_sim_time', default_value='true')

    params_file = PathJoinSubstitution([
        FindPackageShare('bot_yolo'), 'config', 'yolo.yaml',
    ])

    yolo = LifecycleNode(
        package='bot_yolo',
        executable='yolo_node',
        namespace='',
        name='yolo_node',
        output='screen',
        emulate_tty=True,
        parameters=[
            params_file,
            {
                'pt_path':      LaunchConfiguration('pt_path'),
                'engine_path':  LaunchConfiguration('engine_path'),
                'use_sim_time': LaunchConfiguration('use_sim_time'),
            },
        ],
    )

    # Lifecycle autostart: unconfigured -> inactive -> active, mimicking what
    # bot_state_machine's LifecycleManager does on the real robot.
    configure_event = EmitEvent(event=ChangeState(
        lifecycle_node_matcher=matches_action(yolo),
        transition_id=Transition.TRANSITION_CONFIGURE,
    ))

    activate_on_inactive = RegisterEventHandler(OnStateTransition(
        target_lifecycle_node=yolo,
        goal_state='inactive',
        entities=[
            LogInfo(msg='[go2_sim_pkg] yolo_node inactive; activating.'),
            EmitEvent(event=ChangeState(
                lifecycle_node_matcher=matches_action(yolo),
                transition_id=Transition.TRANSITION_ACTIVATE,
            )),
        ],
    ))

    # Delay configure a touch so the model path / CUDA context initialization
    # does not race the node bringup (TensorRT engine build can take >60 s the
    # first time; configure is synchronous).
    configure_after_start = TimerAction(
        period=2.0,
        actions=[configure_event],
        condition=IfCondition(LaunchConfiguration('autostart')),
    )

    return LaunchDescription([
        pt_arg,
        engine_arg,
        autostart,
        use_sim,
        yolo,
        activate_on_inactive,
        configure_after_start,
    ])
