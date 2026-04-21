#!/usr/bin/env python3
"""
sim_cmd_vel_odom.py

Ground-truth odometry bridge for the Gazebo simulation only.

Why this exists
---------------
CHAMP's `state_estimation_node` computes `odom/raw` by fusing `/joint_states`
and `/foot_contacts` through a `message_filters::Synchronizer` with an
ExactTime policy. In the Gazebo bringup those two topics are produced by
different sources (joint_state_broadcaster from ros2_control vs.
champ_gazebo/contact_sensor) whose header stamps never align cleanly, so
the sync callback never fires. As a result `odom/raw` permanently carries
vx = vy = 0, and downstream `footprint_to_odom_ekf` fuses only IMU yaw.

Initial symptom: robot rotates correctly on the map but translation is
frozen, so laser walls "creep in" as the robot walks forward in Gazebo.

An earlier revision of this file fixed that by open-loop integrating
`/cmd_vel`, but open-loop has no feedback: when the robot is blocked by a
wall, the teleop node keeps commanding forward velocity, the open-loop
integrator keeps adding x, and rtabmap happily projects the scan further
and further in front of a robot that is actually standing still. Visible
as "顶到墙了，机器人不动，地图还在往前更新".

Fix strategy
------------
Gazebo already ships a `libgazebo_ros_p3d.so` plugin in go2_description
(`gazebo.xacro`) that publishes the robot's *actual* world pose and twist
on `/odom/ground_truth`. Since this is a sim-only problem, we bridge that
ground-truth odometry into the EKF input topic:

  /odom/ground_truth (frame_id=world, 50 Hz)
     -> /odom/cmd_vel_raw (frame_id=odom, child=base_footprint)

`footprint_to_odom.yaml` reads only the *velocity* columns from odom0 (vx,
vy, vyaw), so the EKF effectively consumes the ground-truth twist. When
the robot is blocked, the true twist is zero and the EKF stops advancing
odom; rtabmap then holds the map still, matching reality.

Frame-of-reference note
-----------------------
libgazebo_ros_p3d.so publishes `WorldLinearVel()` / `WorldAngularVel()` on
the twist field when frame_name is "world" (see upstream
gazebo_plugins/src/gazebo_ros_p3d.cpp). Those are world-frame vectors,
but ROS convention for nav_msgs/Odometry is that twist is expressed in
child_frame_id. EKF consumes it as body-frame. If we republished the
world-frame twist unchanged, a robot spawned facing -x_world and
commanded forward would produce a negative world vx, which EKF would
read as "body vx < 0" → "going backward". Symptom seen by user: web
teleop "forward" makes the map scroll backward.

We therefore rotate the world-frame linear velocity into base_link using
the inverse of the current yaw. Angular velocity about +z is identical
in both frames for planar motion, so it passes through.

This is a sim-only shim. Real hardware keeps CHAMP's closed-loop path.
"""
import math

import rclpy
from rclpy.node import Node
from nav_msgs.msg import Odometry


def _yaw_from_quaternion(x: float, y: float, z: float, w: float) -> float:
    """Extract yaw (rotation about +z) from a unit quaternion."""
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    return math.atan2(siny_cosp, cosy_cosp)


class SimGroundTruthOdomBridge(Node):
    def __init__(self):
        super().__init__('sim_cmd_vel_odom')

        self.declare_parameter('input_topic', '/odom/ground_truth')
        self.declare_parameter('output_topic', '/odom/cmd_vel_raw')
        self.declare_parameter('odom_frame', 'odom')
        self.declare_parameter('base_frame', 'base_footprint')
        # Accepted but unused; kept so existing launch files pass through the
        # same parameter names that the old open-loop implementation took.
        self.declare_parameter('publish_rate', 50.0)
        self.declare_parameter('cmd_vel_topic', '/cmd_vel')
        self.declare_parameter('cmd_vel_timeout', 0.5)

        in_topic = str(self.get_parameter('input_topic').value)
        out_topic = str(self.get_parameter('output_topic').value)
        self.odom_frame = str(self.get_parameter('odom_frame').value)
        self.base_frame = str(self.get_parameter('base_frame').value)

        self._seen = False

        self.pub = self.create_publisher(Odometry, out_topic, 10)
        self.sub = self.create_subscription(Odometry, in_topic, self._cb, 10)

        self.get_logger().info(
            f'sim_cmd_vel_odom (ground-truth bridge): '
            f'{in_topic} (frame=*) -> {out_topic} '
            f'(frame={self.odom_frame}, child={self.base_frame})'
        )

    def _cb(self, msg: Odometry) -> None:
        out = Odometry()
        # Reuse original stamp so EKF sees matching sim time.
        out.header.stamp = msg.header.stamp
        out.header.frame_id = self.odom_frame
        out.child_frame_id = self.base_frame

        # Forward pose verbatim (EKF ignores these per footprint_to_odom.yaml
        # but it's useful for debugging/rviz). Flatten z to keep 2D-mode EKF
        # happy.
        out.pose.pose.position.x = msg.pose.pose.position.x
        out.pose.pose.position.y = msg.pose.pose.position.y
        out.pose.pose.position.z = 0.0
        out.pose.pose.orientation = msg.pose.pose.orientation
        # Covariances on pose (unused by EKF odom0_config but populated so
        # rviz/rqt don't warn).
        out.pose.covariance[0] = 1e-3
        out.pose.covariance[7] = 1e-3
        out.pose.covariance[35] = 1e-3

        # The important bit: twist. p3d publishes *world-frame* linear
        # velocity (see docstring), but EKF wants body-frame in
        # child_frame_id. Rotate (vx_w, vy_w) by -yaw to project into the
        # base_link plane.
        q = msg.pose.pose.orientation
        yaw = _yaw_from_quaternion(q.x, q.y, q.z, q.w)
        c = math.cos(yaw)
        s = math.sin(yaw)
        vx_w = msg.twist.twist.linear.x
        vy_w = msg.twist.twist.linear.y
        # R(-yaw) applied to (vx_w, vy_w)
        vx_b = c * vx_w + s * vy_w
        vy_b = -s * vx_w + c * vy_w

        out.twist.twist.linear.x = vx_b
        out.twist.twist.linear.y = vy_b
        out.twist.twist.linear.z = 0.0
        out.twist.twist.angular.x = 0.0
        out.twist.twist.angular.y = 0.0
        # Angular rate about +z is the same in world and body frames for
        # planar motion (both axes coincide with world +z when roll/pitch
        # are near zero, which holds for a quadruped trunk on flat ground).
        out.twist.twist.angular.z = msg.twist.twist.angular.z
        # Small, non-zero covariances so the EKF gives this source meaningful
        # weight next to /imu/data.
        out.twist.covariance[0] = 1e-3
        out.twist.covariance[7] = 1e-3
        out.twist.covariance[35] = 1e-3

        self.pub.publish(out)

        if not self._seen:
            self.get_logger().info(
                'received first ground-truth odometry message; bridging.'
            )
            self._seen = True


def main(args=None):
    rclpy.init(args=args)
    node = SimGroundTruthOdomBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
