#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""
robot_interface.launch.py for go2_sim_pkg.

Counterpart of go2_pkg/launch/robot_interface.launch.py, but for a Gazebo
simulation (Gazebo Classic + CHAMP + anujjain-dev/unitree-go2-ros2) that
runs in a SEPARATE workspace (/go2_simulation). This adapter launch file
is deliberately minimal; it does NOT start Gazebo itself.

What this launch does
    1) Relay twist_mux output `cmd_vel_out` to the simulator's `/cmd_vel`.
       `twist_mux` (configured by bot_bringup) is the single arbiter of
       velocity commands coming from navigation / rosa / joystick / web.
       CHAMP in the simulator listens on `/cmd_vel`, so we forward.

    2) Launch the stub Sport-mode service node. Without this, upstream
       callers (bot_rosa / bot_state_machine / web UI via rosbridge) would
       hang on service calls that the simulator cannot answer.

    3) The laser scan is produced by the `front_laser` sensor that
       `go2_description/xacro/laser.xacro` attaches to `base_link`.
       Gazebo's `libgazebo_ros_ray_sensor.so` plugin publishes `/scan`
       directly (via `remapping ~/out:=scan`) and owns the `front_laser`
       TF through `robot_state_publisher`, so this adapter no longer
       needs a scan republisher nor a manual `base_link -> laser` TF.

    4) (Stage 4) `map -> odom` TF is produced by AMCL (started inside
       `nav_extras.launch.py`). Stage 3 used a static identity TF here;
       it has been removed so AMCL can publish the real transform.

    5) (Stage 3) Include `nav_extras.launch.py`, which owns `map_server`,
       `amcl` (Stage 4), and the Nav2 `lifecycle_manager`
       (bot_navigation's nav2.launch.py leaves the lifecycle_manager
       commented out).

    6) (Stage 3) Include `bot_navigation/launch/navigation.launch.py` so
       the Nav2 stack comes up as part of `bot_bringup`. On real hardware
       (`go2_pkg`) Nav2 is launched in a separate terminal; for the
       Gazebo simulation we roll everything into a single terminal for
       convenience. This keeps `bot_bringup/bringup.launch.py` untouched
       -- only the simulation adapter takes this shortcut.

What it deliberately does NOT do
    - Start Gazebo. Run it yourself first:
          bash go2_simulation/run.sh --rviz
    - Publish the real Go2 URDF / TF. The simulator already does that;
      bot_description loads a dummy URDF (xacro/robot.xacro) to avoid
      clashing with the simulator's TF tree.

Upstream contract assumed
    - `robot_config.yaml`: robot_model=go2_sim, robot_name=""  (stage 2+
      baseline). Empty robot_name means no TF/topic prefix, which matches
      the simulator's defaults zero-cost.
"""
import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import Node
import yaml


def _load_robot_config(launch_dir: str) -> dict:
    # launch_dir points to <install>/share/go2_sim_pkg/launch
    # walk up 5 levels to reach botbrain_ws/
    workspace_dir = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.dirname(launch_dir)))))
    config_file = os.path.join(workspace_dir, 'robot_config.yaml')
    with open(config_file, 'r') as f:
        return yaml.safe_load(f)['robot_configuration']


def _rtabmap_mode_on() -> bool:
    """Stage 6: read BOTBRAIN_RTABMAP env var to decide whether this
    bringup is running alongside go2_sim_pkg/rtabmap.launch.py.

    When on:
      - stub_mapping is skipped (real rtab_manager will own those services).
      - nav_extras will also skip amcl + map_server (rtabmap publishes
        `map -> odom` instead; static map is irrelevant during SLAM).
    """
    return os.environ.get('BOTBRAIN_RTABMAP', '').strip() in ('1', 'true', 'True', 'TRUE')


def generate_launch_description():
    launch_dir = os.path.dirname(os.path.abspath(__file__))
    config = _load_robot_config(launch_dir)

    robot_name = config.get('robot_name', '') or ''
    prefix = f'{robot_name}/' if robot_name else ''
    rtabmap_mode = _rtabmap_mode_on()

    # twist_mux publishes its arbitrated output on `{ns}/cmd_vel_out`.
    # CHAMP subscribes to `/cmd_vel`. Bridge the two.
    if robot_name:
        cmd_vel_in = f'/{robot_name}/cmd_vel_out'
    else:
        cmd_vel_in = '/cmd_vel_out'
    cmd_vel_out_to_sim = '/cmd_vel'

    cmd_vel_relay = Node(
        package='topic_tools',
        executable='relay',
        name='cmd_vel_relay_to_sim',
        arguments=[cmd_vel_in, cmd_vel_out_to_sim],
        output='screen',
        parameters=[{'use_sim_time': True}],
    )

    # --------------------------------------------------------------
    # Ground-truth odometry bridge for the Gazebo sim.
    #
    # CHAMP's state_estimation_node depends on an ExactTime sync of
    # /joint_states + /foot_contacts. In the Gazebo bringup those two
    # streams come from different time sources (ros2_control's
    # joint_state_broadcaster vs champ_gazebo/contact_sensor), so the
    # sync never fires and /odom/raw permanently carries vx=vy=0.
    # That caused the symptom "map walls creep toward the robot while
    # rotation tracks correctly": IMU yaw still reaches the EKF, but
    # translation never does.
    #
    # An earlier revision of sim_cmd_vel_odom.py fixed this by open-loop
    # integrating /cmd_vel. That created a worse failure mode: when the
    # robot hits a wall and cannot move, teleop keeps sending forward
    # twist, the integrator keeps reporting motion, and rtabmap paints
    # the scans further and further in front of a standing-still robot.
    # Symptom seen on user workstation: "robot stuck against wall but
    # map keeps extending forward".
    #
    # Current implementation bridges Gazebo's libgazebo_ros_p3d.so
    # ground-truth pose plugin (/odom/ground_truth, published from
    # go2_description/xacro/gazebo.xacro) onto /odom/cmd_vel_raw with
    # frame_id=odom. footprint_to_odom.yaml consumes the velocity columns
    # and the result is a real, feedback-driven odom. Sim-only shim.
    # --------------------------------------------------------------
    sim_cmd_vel_odom = Node(
        package='go2_sim_pkg',
        executable='sim_cmd_vel_odom.py',
        name='sim_cmd_vel_odom',
        output='screen',
        parameters=[{
            'use_sim_time': True,
            'input_topic': '/odom/ground_truth',
            'output_topic': '/odom/cmd_vel_raw',
            'odom_frame': 'odom',
            'base_frame': 'base_footprint',
        }],
    )

    # ------------------------------------------------------------------
    # /scan -> /scan_filtered: drop hits on the robot's own body and
    # max-range clipped "phantom wall" readings. See scan_filter.py for
    # the full rationale. Downstream consumers (rtabmap in particular)
    # should subscribe to /scan_filtered instead of raw /scan.
    # ------------------------------------------------------------------
    scan_filter = Node(
        package='go2_sim_pkg',
        executable='scan_filter.py',
        name='scan_filter',
        output='screen',
        parameters=[{
            'use_sim_time': True,
            'input_topic': '/scan',
            'output_topic': '/scan_filtered',
            'min_valid': 0.5,
            'max_valid': 9.5,
        }],
    )

    stub_services = Node(
        package='go2_sim_pkg',
        executable='go2_sim_stub_services.py',
        name='go2_sim_stub_services',
        namespace=robot_name,
        output='screen',
        parameters=[{'use_sim_time': True}],
    )

    # RTAB-Map manager is not running in the Gazebo bringup, so stub out the
    # mapping / localization services the Maps web UI and bot_state_machine
    # depend on. Service names are root-relative (see the stub source), so
    # leaving namespace unset keeps them at /list_db_files etc.
    stub_mapping = Node(
        package='go2_sim_pkg',
        executable='go2_sim_stub_mapping.py',
        name='go2_sim_stub_mapping',
        output='screen',
        parameters=[{'use_sim_time': True}],
    )

    # ------------------------------------------------------------------
    # Bridge the dummy URDF subtree to the simulator's TF tree.
    #
    # bot_description spawns a robot_state_publisher loading
    # `go2_sim_pkg/xacro/robot.xacro`, which publishes on /tf_static:
    #     {prefix}sim_dummy_base -> {prefix}interface_link
    # A second static TF (from bot_description) then chains:
    #     {prefix}interface_link -> {prefix}botbrain_base
    #
    # Without an attachment point the dummy subtree is disconnected from the
    # simulator's `odom -> base_footprint -> base_link -> trunk -> ...` tree,
    # which is what RViz's Fixed Frame (odom) normally sits on. The model
    # renders at startup, but once RViz's TF cache stabilizes it reports
    # "No transform from [interface_link]/[sim_dummy_base] to [odom]" for
    # every dummy link.
    #
    # Attach `sim_dummy_base` to the simulator's `base_link` (the Go2 body
    # frame published by CHAMP) so the whole chain is reachable from odom.
    # We attach at sim_dummy_base (not interface_link) on purpose: the dummy
    # URDF already publishes `sim_dummy_base -> interface_link`, and TF
    # forbids a link from having two parents.
    sim_body_frame = 'base_link'  # CHAMP-published; unprefixed in sim
    dummy_root_to_sim = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        name='static_tf_sim_body_to_dummy',
        namespace=robot_name,
        arguments=[
            '--x', '0', '--y', '0', '--z', '0',
            '--roll', '0', '--pitch', '0', '--yaw', '0',
            '--frame-id', sim_body_frame,
            '--child-frame-id', f'{prefix}sim_dummy_base',
        ],
        output='screen',
    )

    # ------------------------------------------------------------------
    # Stage 3: map_server + lifecycle_manager (separate launch for clarity)
    # Stage 4: nav_extras also brings up AMCL which owns the map->odom TF.
    # ------------------------------------------------------------------
    nav_extras = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(get_package_share_directory('go2_sim_pkg'),
                         'launch', 'nav_extras.launch.py')
        )
    )

    # ------------------------------------------------------------------
    # Stage 3: auto-launch Nav2 from bot_navigation (sim convenience).
    # On real hardware Nav2 is started in a separate terminal; for the
    # simulation we bundle everything into `bot_bringup` to keep the
    # day-to-day workflow to a single command.
    # ------------------------------------------------------------------
    bot_navigation_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(get_package_share_directory('bot_navigation'),
                         'launch', 'navigation.launch.py')
        )
    )

    actions = [
        cmd_vel_relay,
        sim_cmd_vel_odom,
        scan_filter,
        stub_services,
        dummy_root_to_sim,
        nav_extras,
        bot_navigation_launch,
    ]
    # Stage 6: the stub mapping node must NOT run alongside the real
    # rtab_manager — both would try to advertise /list_db_files etc.
    if not rtabmap_mode:
        actions.insert(2, stub_mapping)
    else:
        print('[go2_sim_pkg] BOTBRAIN_RTABMAP=1 -> skipping stub_mapping '
              '(expect go2_sim_pkg/rtabmap.launch.py to own those services).')

    return LaunchDescription(actions)
