#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NiceGUI web application main entry point - Simplified version"""

import logging
import threading
import time
from nicegui import ui, app
import traceback

from tms_dashboard.config import DEFAULT_HOST, DEFAULT_PORT, NICEGUI_PORT, STATIC_DIR
from tms_dashboard.config import MEP_WINDOW_START_MS, MEP_WINDOW_END_MS
from tms_dashboard.config import (
    EMG_BACKEND, BRAINPRODUCTS_HOST, BRAINPRODUCTS_PORT,
    BRAINPRODUCTS_CHANNEL, BRAINPRODUCTS_TMS_MARKERS,
)
from tms_dashboard.constants import TriggerType

from tms_dashboard.core.dashboard_state import DashboardState
from tms_dashboard.core.robot_config_state import RobotConfigState
from tms_dashboard.core.modules.socket_client import SocketClient
from tms_dashboard.core.modules.emg_connection import EMGConnection
from tms_dashboard.core.modules.neuroone import neuroOne
from tms_dashboard.core.modules.brainproducts import BrainProductsConnection
from tms_dashboard.core.message_handler import MessageHandler
from tms_dashboard.core.message_emit import Message2Server
from tms_dashboard.nicegui_app.update_dashboard import UpdateDashboard
from tms_dashboard.nicegui_app.client_manager import ClientManager
from tms_dashboard.nicegui_app.ui_state import DashboardUI

from tms_dashboard.nicegui_app.ui import create_header, create_dashboard_tabs

logger = logging.getLogger(__name__)

# Global shared instances (persist across all sessions)
client_manager = ClientManager()
dashboard = DashboardState()
robot_config = RobotConfigState()
socket_client = SocketClient(f"http://{DEFAULT_HOST}:{DEFAULT_PORT}")
message_emit = Message2Server(socket_client, dashboard)
message_handler = MessageHandler(socket_client, dashboard, robot_config, message_emit)
emg_connection: EMGConnection
if EMG_BACKEND == 'neuroone':
    emg_connection = neuroOne(
        num_trial=20, t_min=MEP_WINDOW_START_MS, t_max=MEP_WINDOW_END_MS,
        ch=33, trigger_type_interest=TriggerType.STIMULUS,
    )
elif EMG_BACKEND == 'brainproducts':
    emg_connection = BrainProductsConnection(
        host=BRAINPRODUCTS_HOST, port=BRAINPRODUCTS_PORT,
        num_trial=20, t_min=MEP_WINDOW_START_MS, t_max=MEP_WINDOW_END_MS,
        channel=BRAINPRODUCTS_CHANNEL, tms_markers=BRAINPRODUCTS_TMS_MARKERS,
    )
else:
    raise ValueError(f'Unknown EMG backend: {EMG_BACKEND!r}')
update_dashboard = UpdateDashboard(dashboard, emg_connection, client_manager)

# Flag to ensure background thread starts only once
_background_thread_started = False

def start_background_services():
    """Start background services (socket client and message processing thread).
    
    This function is called only once, regardless of how many sessions are created.
    """
    global _background_thread_started
    
    if _background_thread_started:
        return
    
    _background_thread_started = True
    
    # Background thread for message processing
    def process_messages_loop():
        """Continuously process messages and update dashboard (non-UI work only)."""
        while True:
            try:
                time.sleep(0.1)
                message_handler.process_messages()

                if emg_connection.get_connection() and emg_connection.get_status():
                    dashboard.mep_sampling_rate = emg_connection.get_sampling_rate()
                    mep_history = list(emg_connection.get_triggered_window())
                    dashboard.update_mep_history(mep_history,
                                                emg_connection.t_min,
                                                emg_connection.t_max,
                                                dashboard.mep_sampling_rate)
                else:
                    if dashboard.get_all_state_mep():
                        dashboard.reset_all_state_mep()

                if dashboard.status_new_mep:
                    new_meps_only = [dashboard.mep_p2p_history_baseline[i] for i in dashboard.new_meps_index]
                    message_emit.send_mep_value(new_meps_only)

            except Exception as e:
                print("Error processing messages", e)
                traceback.print_exc()

    # Start socket client
    socket_client.connect()
    emg_connection.start()
    app.on_shutdown(emg_connection.stop)
    
    # Start message processing thread (non-UI work only)
    threading.Thread(target=process_messages_loop, daemon=True, name="MessageProcessor").start()
    print("Background services started (socket client + message processor)")

@ui.page('/')
def index():
    """Main page builder - called for each new session/reload.
    
    Uses shared global dashboard instance, so state persists across reloads.
    """
    # Remove default body margins/padding and set gap to 0
    ui.add_head_html('''
        <style>
            :root {
                --nicegui-default-gap: 0;
                --nicegui-default-padding: 0.5rem;
            }
            body {
                margin: 0 !important;
                padding: 0 !important;
            }
        </style>
    ''')
    
    # Create per-session UI state
    client = ui.context.client
    ui_state = DashboardUI(client_id=client.id)
    client_manager.register(ui_state)
    
    # Register cleanup on disconnect
    client.on_disconnect(lambda: client_manager.unregister(ui_state))
    client.on_connect(lambda: client_manager.register(ui_state))
    client.on_delete(lambda: client_manager.unregister(ui_state))

    # Build UI using shared dashboard instance and per-session UI state
    create_header(dashboard, robot_config, message_emit)
    create_dashboard_tabs(dashboard, message_emit, ui_state)

    # Per-client UI update timer — runs on NiceGUI's event loop, not a background thread
    def update_client_ui():
        if not client.has_socket_connection:
            return
        try:
            update_dashboard.update_single(ui_state)
        except Exception:
            logger.exception('UI update failed: client=%s', ui_state.client_id)

    update_timer = ui.timer(0.1, update_client_ui)
    client.on_disconnect(update_timer.deactivate)
    client.on_connect(update_timer.activate)
    client.on_delete(lambda: update_timer.cancel(with_current_invocation=True))


def main():
    """Main entry point for NiceGUI application."""
    
    # Start background services once
    start_background_services()
    
    # Serve static files
    app.add_static_files('/static', str(STATIC_DIR))
    
    # Run NiceGUI server
    ui.run(
        port=NICEGUI_PORT,
        reload=False,
        show=False,
        title="TMS Dashboard",
        favicon="🧠"
    )


if __name__ == "__main__":
    main()
