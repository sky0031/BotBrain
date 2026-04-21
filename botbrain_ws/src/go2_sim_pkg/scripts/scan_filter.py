#!/usr/bin/env python3
"""
scan_filter.py

Drops laser readings that came back too close or too far.

Why this exists
---------------
The Go2 simulation's front_laser is mounted low enough on the trunk that a
sizable fraction of its 360° sweep hits the dog's own hip/leg links. Those
rays come back with range < min_range and Gazebo reports them as 0.0, which
rtabmap happily paints as "obstacles sitting right on top of the robot".
The visible symptom is a small red halo in rviz that follows the robot and
walls that appear to creep forward as the robot walks.

We also fold in a max-range trim: rays that hit nothing within laser max
range get clipped to `max_range` by the Gazebo plugin, which again fools
rtabmap into drawing a fake ring of walls at the sensor horizon.

Both failure modes are cured with the same tool: replace any value outside
[min_valid, max_valid] with +inf so downstream SLAM treats the ray as "no
information", not as an obstacle.

This is sim-only; the real Go2 rplidar does not have this self-occlusion
issue and already filters near returns.
"""
import math

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import LaserScan


class ScanFilter(Node):
    def __init__(self):
        super().__init__('scan_filter')

        self.declare_parameter('input_topic', '/scan')
        self.declare_parameter('output_topic', '/scan_filtered')
        self.declare_parameter('min_valid', 0.5)
        self.declare_parameter('max_valid', 9.5)

        self.min_valid = float(self.get_parameter('min_valid').value)
        self.max_valid = float(self.get_parameter('max_valid').value)
        in_topic = str(self.get_parameter('input_topic').value)
        out_topic = str(self.get_parameter('output_topic').value)

        self.pub = self.create_publisher(LaserScan, out_topic, 10)
        self.sub = self.create_subscription(
            LaserScan, in_topic, self._cb, 10)

        self._stats_printed = False

        self.get_logger().info(
            f'scan_filter: {in_topic} -> {out_topic}, '
            f'keep ranges in [{self.min_valid}, {self.max_valid}] m'
        )

    def _cb(self, msg: LaserScan) -> None:
        inf = float('inf')
        mn = self.min_valid
        mx = self.max_valid

        kept = 0
        dropped_low = 0
        dropped_high = 0
        dropped_bad = 0

        new_ranges = list(msg.ranges)
        for i, r in enumerate(new_ranges):
            if math.isnan(r) or math.isinf(r):
                new_ranges[i] = inf
                dropped_bad += 1
            elif r <= 0.0 or r < mn:
                new_ranges[i] = inf
                dropped_low += 1
            elif r > mx:
                new_ranges[i] = inf
                dropped_high += 1
            else:
                kept += 1

        # Update msg.range_min/range_max so downstream nodes see consistent
        # bounds with our filter window. Keeping the original msg.range_max
        # would make rtabmap treat readings near 9.5m as valid-but-long.
        msg.ranges = new_ranges
        msg.range_min = max(msg.range_min, mn)
        msg.range_max = min(msg.range_max, mx)
        self.pub.publish(msg)

        if not self._stats_printed:
            self.get_logger().info(
                f'first scan filtered: kept={kept}, '
                f'dropped (self)={dropped_low}, dropped (far)={dropped_high}, '
                f'dropped (nan/inf)={dropped_bad}'
            )
            self._stats_printed = True


def main(args=None):
    rclpy.init(args=args)
    node = ScanFilter()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
