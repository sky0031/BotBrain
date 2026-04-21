#!/usr/bin/env python3
"""
rtabmap.launch.py for go2_sim_pkg.

Stage-6 Mapping / Localization for the Gazebo simulation. This launch drives
RTAB-Map against the Gazebo RGB-D camera (set up in Stage 5) and wires up
`bot_localization/rtab_manager.py` so the Maps page in the web UI can list /
create / save / load / delete `.db` databases exactly the way it does on real
hardware.

Differences vs. bot_localization/launch/rtabmap_single_camera.launch.py
    1. use_sim_time=True  (the real-hardware launch hard-codes False).
    2. Depth topic: Gazebo publishes /front_camera/depth/image_rect_raw, but
       RTAB-Map (following real-hardware contract) subscribes to
       /front_camera/aligned_depth_to_color/image_raw. In the simulation the
       depth stream is already aligned to the color optical frame (same
       sensor), so a topic_tools/relay just renames it; no resampling needed.
    3. Default mode is **mapping** (Mem/IncrementalMemory=True). The real
       launch defaults to localization-only because production pipelines do
       not want the map to mutate. Override with `mode:=localization`.
    4. rtab_manager is started alongside and auto-driven through the
       lifecycle (unconfigured -> inactive -> active), mirroring what
       bot_state_machine does on the robot.

Expected upstream contract
    - Terminal A: `bash go2_simulation/run.sh --rviz`
    - Terminal B: `BOTBRAIN_RTABMAP=1 ros2 launch bot_bringup bringup.launch.py`
        * BOTBRAIN_RTABMAP=1 tells robot_interface.launch.py to NOT start
          the stub_mapping node (so rtab_manager owns those services).
        * It also tells nav_extras.launch.py to NOT start AMCL, so rtabmap
          is the sole publisher of `map -> odom`.
    - Terminal C: this launch. Run it after bringup is up so CHAMP is
      publishing odom and /front_camera/color/* topics.

Usage
    ros2 launch go2_sim_pkg rtabmap.launch.py                   # mapping
    ros2 launch go2_sim_pkg rtabmap.launch.py mode:=localization

Database directory
    rtab_manager stores / scans for .db files in
        botbrain_ws/src/go2_sim_pkg/maps/
    (resolved at runtime via robot_model=go2_sim).
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    EmitEvent,
    LogInfo,
    OpaqueFunction,
    RegisterEventHandler,
    TimerAction,
)
from launch.events import matches_action
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import LifecycleNode, Node
from launch_ros.event_handlers import OnStateTransition
from launch_ros.events.lifecycle import ChangeState
from lifecycle_msgs.msg import Transition
import yaml


def _load_robot_config(launch_dir: str) -> dict:
    workspace_dir = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.dirname(launch_dir)))))
    config_file = os.path.join(workspace_dir, 'robot_config.yaml')
    with open(config_file, 'r') as f:
        return yaml.safe_load(f)['robot_configuration']


def generate_launch_description():
    launch_dir = os.path.dirname(os.path.abspath(__file__))
    config = _load_robot_config(launch_dir)

    robot_name = config.get('robot_name', '') or ''
    robot_model = config['robot_model']
    prefix = f'{robot_name}/' if robot_name else ''

    default_map = config.get('default_map') or 'rtabmap_sim.db'
    database_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.dirname(launch_dir))))),
        'src', f'{robot_model}_pkg', 'maps',
    )
    os.makedirs(database_dir, exist_ok=True)
    default_database_path = os.path.join(database_dir, default_map)

    mode_arg = DeclareLaunchArgument(
        'mode',
        default_value='mapping',
        description="'mapping' to build/extend a map, 'localization' to "
                    "re-localize against an existing map.",
    )
    db_arg = DeclareLaunchArgument(
        'database_path',
        default_value=default_database_path,
        description='Full path to the RTAB-Map .db file. '
                    'Defaults to maps/<default_map> under go2_sim_pkg.',
    )

    # Rename Gazebo's /front_camera/depth/image_rect_raw to the topic name
    # real-hardware RTAB-Map expects. In the sim the streams share an
    # optical frame, so the data itself is identical (already aligned).
    depth_relay = Node(
        package='topic_tools',
        executable='relay',
        name='depth_to_aligned_relay',
        arguments=[
            '/front_camera/depth/image_rect_raw',
            '/front_camera/aligned_depth_to_color/image_raw',
        ],
        output='screen',
        parameters=[{'use_sim_time': True}],
    )

    def _build_rtabmap(context, *args, **kwargs):
        """Construct the rtabmap node with the LaunchConfigurations resolved
        to plain Python strings. This avoids launch_ros's yaml.safe_load()
        path that would turn 'True'/'False' Substitutions into real bools --
        rtabmap internally declares Mem/IncrementalMemory as a string
        parameter, so it would reject the bool."""
        mode_val = LaunchConfiguration('mode').perform(context)
        db_val = LaunchConfiguration('database_path').perform(context)
        incremental_memory = 'true' if mode_val == 'mapping' else 'false'

        return [Node(
            package='rtabmap_slam',
            executable='rtabmap',
            name='rtabmap',
            namespace=robot_name,
            output='screen',
            parameters=[
                {
                    'subscribe_depth': True,
                    'subscribe_rgb': True,
                    'subscribe_scan': True,
                    'frame_id': f'{prefix}base_link',
                    'map_frame_id': f'{prefix}map',
                    'odom_frame_id': f'{prefix}odom',
                    'approx_sync': True,
                    'wait_for_transform': 0.5,
                    'approx_sync_max_interval': 0.2,
                    'sync_queue_size': 20,
                    'use_sim_time': True,
                    'Rtabmap/DetectionRate': '1.0',
                    'Reg/Force3DoF': 'true',
                    'Reg/Strategy': '1',
                    'Icp/PointToPlane': 'false',
                    'Icp/VoxelSize': '0.05',
                    'Icp/MaxCorrespondenceDistance': '0.5',
                    'Icp/Iterations': '30',
                    'Icp/Epsilon': '0.001',
                    'Icp/MaxTranslation': '3',
                    'Icp/CorrespondenceRatio': '0.2',
                    'Icp/OutlierRatio': '0.7',
                    'RGBD/ProximityBySpace': 'true',
                    'RGBD/ProximityPathMaxNeighbors': '10',
                    'RGBD/AngularUpdate': '0.05',
                    'RGBD/LinearUpdate': '0.05',
                    'Grid/FromDepth': 'false',
                    'Grid/RayTracing': 'true',
                    'Grid/3D': 'false',
                    'Grid/RangeMax': '9.5',
                    'Grid/CellSize': '0.05',
                    'Grid/NormalsSegmentation': 'false',
                    'Grid/MaxGroundHeight': '0.05',
                    'Grid/MaxObstacleHeight': '0.8',
                    'Optimizer/GravitySigma': '0.0',
                    'delete_db_on_start': False,
                    'Mem/IncrementalMemory': incremental_memory,
                    'Mem/InitWMWithAllNodes': 'True',
                    'Mem/DepthAsMask': 'False',
                    'Vis/MaxFeatures': '500',
                    'Vis/MinInliers': '10',
                    'database_path': db_val,
                },
            ],
            remappings=[
                ('rgb/image', '/front_camera/color/image_raw'),
                ('depth/image',
                 '/front_camera/aligned_depth_to_color/image_raw'),
                ('rgb/camera_info', '/front_camera/color/camera_info'),
                # Use /scan_filtered (produced by go2_sim_pkg/scan_filter.py)
                # instead of raw /scan to drop self-hits and phantom
                # max-range returns that otherwise land in the grid as fake
                # walls that follow the robot. See scan_filter.py for detail.
                ('scan', '/scan_filtered'),
                ('odom', '/odom'),
            ],
        )]

    rtabmap_node = OpaqueFunction(function=_build_rtabmap)

    # rtab_manager exposes the web-UI-facing services (list_db_files,
    # set_mapping, save_database, load_database, delete_database,
    # get_current_database, set_default_map). It is a LifecycleNode: its
    # on_configure waits for rtabmap's Empty services, so we only trigger
    # CONFIGURE once rtabmap has had time to come up.
    rtab_manager_node = LifecycleNode(
        package='bot_localization',
        executable='rtab_manager.py',
        namespace=robot_name,
        name='rtab_manager',
        output='screen',
        parameters=[{
            'robot_model': robot_model,
            'use_sim_time': True,
        }],
    )

    configure_event = EmitEvent(event=ChangeState(
        lifecycle_node_matcher=matches_action(rtab_manager_node),
        transition_id=Transition.TRANSITION_CONFIGURE,
    ))

    activate_on_inactive = RegisterEventHandler(OnStateTransition(
        target_lifecycle_node=rtab_manager_node,
        goal_state='inactive',
        entities=[
            LogInfo(msg='[go2_sim_pkg] rtab_manager inactive; activating.'),
            EmitEvent(event=ChangeState(
                lifecycle_node_matcher=matches_action(rtab_manager_node),
                transition_id=Transition.TRANSITION_ACTIVATE,
            )),
        ],
    ))

    # rtabmap itself takes a few seconds to advertise its Empty services and
    # another 1-2 s for the first RGB-D sync to stabilize. Wait ~8 s before
    # configuring the manager; rtab_manager's on_configure also has a 60 s
    # wait_for_service as a safety net.
    configure_after_start = TimerAction(
        period=8.0,
        actions=[configure_event],
    )

    return LaunchDescription([
        mode_arg,
        db_arg,
        depth_relay,
        rtabmap_node,
        rtab_manager_node,
        activate_on_inactive,
        configure_after_start,
    ])
