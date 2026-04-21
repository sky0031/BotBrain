#!/usr/bin/env python3
"""
go2_sim_stub_services.py

A single rclpy node that exposes the full set of Sport-mode services that the
real `go2_pkg/go2_write.py` would provide on a physical Go2. In simulation
there is no Sport API, so every service here simply:

    - logs the incoming request,
    - returns success=True,
    - returns a short message indicating it is a simulation stub.

Without this node, BotBrain components like bot_rosa, bot_state_machine, and
the web UI (via rosbridge) would hang on service calls that never get
answered, preventing the whole bringup from reaching a usable state.

Service contract mirrors go2_pkg/scripts/go2_write.py on_configure() exactly.
"""
import rclpy
from rclpy.node import Node
from std_srvs.srv import SetBool
from bot_custom_interfaces.srv import (
    Mode,
    Pose,
    BodyHeight,
    ContinuousGait,
    Euler,
    FootRaiseHeight,
    SwitchGait,
    SwitchJoystick,
    SpeedLevel,
    CurrentMode,
    LightControl,
    ObstacleAvoidance,
)


class Go2SimStubServices(Node):
    """Dummy implementations for all Go2 Sport-mode services used by BotBrain."""

    def __init__(self) -> None:
        super().__init__('go2_sim_stub_services')

        # Services mirror the full set declared in go2_pkg/scripts/go2_write.py.
        # All service names are RELATIVE so they end up under the node namespace
        # (matching the real robot's layout).
        self.create_service(Mode,                'mode',                self._mode_cb)
        self.create_service(Pose,                'pose',                self._pose_cb)
        self.create_service(BodyHeight,          'body_height',         self._body_height_cb)
        self.create_service(ContinuousGait,      'continuous_gait',     self._continuous_gait_cb)
        self.create_service(Euler,               'euler',               self._euler_cb)
        self.create_service(FootRaiseHeight,     'foot_raise_height',   self._foot_raise_height_cb)
        self.create_service(SwitchGait,          'switch_gait',         self._switch_gait_cb)
        self.create_service(SwitchJoystick,      'switch_joystick',     self._switch_joystick_cb)
        self.create_service(SpeedLevel,          'speed_level',         self._speed_level_cb)
        self.create_service(CurrentMode,         'current_mode',        self._current_mode_cb)
        self.create_service(SetBool,             'emergency_stop',      self._emergency_stop_cb)
        self.create_service(LightControl,        'light_control',       self._light_control_cb)
        self.create_service(ObstacleAvoidance,   'obstacle_avoidance',  self._obstacle_avoidance_cb)

        self._current_mode_value = 'idle'
        self.get_logger().info(
            'go2_sim_stub_services ready: 13 Sport-mode services stubbed out.'
        )

    # --- individual callbacks --------------------------------------------------
    # Each callback logs the call and fills in the expected response fields.
    # Response schemas differ slightly (some have `message`, some don't), so we
    # can't share a single implementation without branching per-type.

    def _mode_cb(self, request, response):
        self.get_logger().info(f'[stub] mode(mode="{request.mode}")')
        self._current_mode_value = request.mode
        response.success = True
        response.message = 'sim stub: mode accepted'
        return response

    def _pose_cb(self, request, response):
        self.get_logger().info(f'[stub] pose(flag={request.flag})')
        response.success = True
        return response

    def _body_height_cb(self, request, response):
        self.get_logger().info(f'[stub] body_height(height={request.height:.3f})')
        response.success = True
        response.message = 'sim stub'
        return response

    def _continuous_gait_cb(self, request, response):
        self.get_logger().info(f'[stub] continuous_gait(flag={request.flag})')
        response.success = True
        return response

    def _euler_cb(self, request, response):
        self.get_logger().info(
            f'[stub] euler(roll={request.roll:.3f}, '
            f'pitch={request.pitch:.3f}, yaw={request.yaw:.3f})'
        )
        response.success = True
        response.message = 'sim stub'
        return response

    def _foot_raise_height_cb(self, request, response):
        self.get_logger().info(f'[stub] foot_raise_height(height={request.height:.3f})')
        response.success = True
        response.message = 'sim stub'
        return response

    def _switch_gait_cb(self, request, response):
        self.get_logger().info(f'[stub] switch_gait(d={request.d})')
        response.success = True
        response.message = 'sim stub'
        return response

    def _switch_joystick_cb(self, request, response):
        self.get_logger().info(f'[stub] switch_joystick(flag={request.flag})')
        response.success = True
        return response

    def _speed_level_cb(self, request, response):
        self.get_logger().info(f'[stub] speed_level(level={request.level})')
        response.success = True
        response.message = 'sim stub'
        return response

    def _current_mode_cb(self, request, response):
        self.get_logger().info('[stub] current_mode()')
        response.mode = self._current_mode_value
        return response

    def _emergency_stop_cb(self, request, response):
        self.get_logger().info(f'[stub] emergency_stop(data={request.data})')
        response.success = True
        response.message = 'sim stub: no physical e-stop to engage'
        return response

    def _light_control_cb(self, request, response):
        self.get_logger().info(
            f'[stub] light_control(control={request.control}, '
            f'brightness={request.brightness})'
        )
        response.success = True
        response.message = 'sim stub'
        return response

    def _obstacle_avoidance_cb(self, request, response):
        self.get_logger().info(f'[stub] obstacle_avoidance(control={request.control})')
        response.success = True
        response.message = 'sim stub'
        return response


def main(args=None):
    rclpy.init(args=args)
    node = Go2SimStubServices()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
