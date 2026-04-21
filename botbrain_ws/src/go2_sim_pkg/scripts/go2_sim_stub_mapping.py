#!/usr/bin/env python3
"""
go2_sim_stub_mapping.py

Sim-side counterpart of bot_localization/rtab_manager.py. On a real robot the
RTAB-Map lifecycle manager exposes a handful of services that the web UI
(Maps page) and bot_state_machine rely on:

    /list_db_files        (bot_localization_interfaces/ListDbFiles)
    /get_current_database (std_srvs/Trigger)
    /load_database        (bot_localization_interfaces/LoadDB)
    /set_mapping          (bot_localization_interfaces/SetMapping)
    /set_localization     (bot_localization_interfaces/SetLocalization)
    /save_database        (bot_localization_interfaces/SaveDatabase)
    /delete_database      (bot_localization_interfaces/DeleteDB)

We don't run RTAB-Map in the Gazebo bringup, so these would otherwise be
missing and any call from rosbridge (e.g. the Maps UI calling
`listDatabaseFiles`) crashes with `InvalidServiceException: Service ...
does not exist`.

This node satisfies the contract with minimal in-memory state so the UI
flows (list / load / start-mapping / stop-mapping / delete) succeed without
a real mapping backend. It intentionally does not touch disk.
"""
import rclpy
from rclpy.node import Node
from std_srvs.srv import Trigger

from bot_localization_interfaces.srv import (
    ListDbFiles,
    LoadDB,
    SetMapping,
    SetLocalization,
    SaveDatabase,
    DeleteDB,
)


class Go2SimStubMapping(Node):
    """Dummy RTAB-Map manager services for simulation."""

    def __init__(self) -> None:
        super().__init__('go2_sim_stub_mapping')

        # Service names are published at the root (no namespace) because the
        # web UI and rtab_manager both use root-relative names like
        # "/list_db_files", matching the production contract.
        self.create_service(ListDbFiles,      '/list_db_files',        self._list_db_files_cb)
        self.create_service(Trigger,          '/get_current_database', self._get_current_db_cb)
        self.create_service(LoadDB,           '/load_database',        self._load_database_cb)
        self.create_service(SetMapping,       '/set_mapping',          self._set_mapping_cb)
        self.create_service(SetLocalization,  '/set_localization',     self._set_localization_cb)
        self.create_service(SaveDatabase,     '/save_database',        self._save_database_cb)
        self.create_service(DeleteDB,         '/delete_database',      self._delete_database_cb)

        # Pretend empty database directory; the Maps UI then shows "no maps"
        # rather than surfacing a service-missing error.
        self._db_files: list[str] = []
        self._current_db: str = ''
        self._mode: str = 'idle'  # 'idle' | 'mapping' | 'localization'

        self.get_logger().info(
            'go2_sim_stub_mapping ready: 7 RTAB-Map manager services stubbed out.'
        )

    def _list_db_files_cb(self, request, response):
        self.get_logger().info('[stub] list_db_files()')
        response.success = True
        response.message = f'sim stub: {len(self._db_files)} file(s)'
        response.db_files = list(self._db_files)
        return response

    def _get_current_db_cb(self, request, response):
        self.get_logger().info('[stub] get_current_database()')
        if self._current_db:
            response.success = True
            response.message = self._current_db
        else:
            # Matches real-robot semantics: no active DB -> success=False,
            # and the web UI treats that as "no active map" (not an error).
            response.success = False
            response.message = 'sim stub: no active database'
        return response

    def _load_database_cb(self, request, response):
        self.get_logger().info(
            f'[stub] load_database(path="{request.database_path}", '
            f'clear_db={request.clear_db})'
        )
        self._current_db = request.database_path or ''
        if self._current_db and self._current_db not in self._db_files:
            self._db_files.append(self._current_db)
        response.success = True
        response.message = 'sim stub: database loaded (in-memory only)'
        return response

    def _set_mapping_cb(self, request, response):
        self.get_logger().info(
            f'[stub] set_mapping(path="{request.database_path}", '
            f'clear_db={request.clear_db})'
        )
        self._mode = 'mapping'
        if request.database_path:
            self._current_db = request.database_path
            if self._current_db not in self._db_files:
                self._db_files.append(self._current_db)
        response.success = True
        response.message = 'sim stub: mapping mode (no RTAB-Map running)'
        return response

    def _set_localization_cb(self, request, response):
        self.get_logger().info('[stub] set_localization()')
        self._mode = 'localization'
        response.success = True
        response.message = 'sim stub: localization mode (no RTAB-Map running)'
        return response

    def _save_database_cb(self, request, response):
        self.get_logger().info('[stub] save_database()')
        # Mirror real behavior: save implicitly switches to localization.
        self._mode = 'localization'
        response.success = True
        response.message = 'sim stub: database saved (in-memory only)'
        return response

    def _delete_database_cb(self, request, response):
        target = request.database_path or ''
        self.get_logger().info(f'[stub] delete_database(path="{target}")')
        if target and target in self._db_files:
            self._db_files.remove(target)
            if self._current_db == target:
                self._current_db = ''
            response.success = True
            response.message = f'sim stub: deleted {target}'
        else:
            response.success = False
            response.message = f'sim stub: "{target}" not found'
        return response


def main(args=None):
    rclpy.init(args=args)
    node = Go2SimStubMapping()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
