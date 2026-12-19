"""NiceGUI dashboard with one acquisition shared by all clients."""

import logging
import threading

from nicegui import app, ui

from tms_dashboard.config import (
    DATA_DIR, DEFAULT_HOST, DEFAULT_PORT, MEP_WINDOW_END_MS, MEP_WINDOW_START_MS,
    NICEGUI_PORT, STATIC_DIR,
)
from tms_dashboard.constants import TriggerType
from tms_dashboard.core.dashboard_state import DashboardState
from tms_dashboard.core.message_emit import Message2Server
from tms_dashboard.core.message_handler import MessageHandler
from tms_dashboard.core.modules.emg_connection import EMGConnection
from tms_dashboard.core.modules.neuroone import neuroOne
from tms_dashboard.core.modules.socket_client import SocketClient
from tms_dashboard.core.robot_config_state import RobotConfigState
from tms_dashboard.nicegui_app.ui import create_dashboard_tabs, create_header
from tms_dashboard.nicegui_app.ui_state import DashboardUI
from tms_dashboard.nicegui_app.update_dashboard import UpdateDashboard

logger = logging.getLogger(__name__)


def create_page(dashboard, robot_config, message_emit, update_dashboard):
    """Build the widgets and update timer for one client."""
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

    client = ui.context.client
    ui_state = DashboardUI(client_id=client.id)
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
    DATA_DIR.mkdir(exist_ok=True)
    dashboard = DashboardState()
    robot_config = RobotConfigState()
    socket_client = SocketClient(f"http://{DEFAULT_HOST}:{DEFAULT_PORT}")
    message_emit = Message2Server(socket_client, dashboard)
    message_handler = MessageHandler(socket_client, dashboard, robot_config, message_emit)
    emg_connection: EMGConnection = neuroOne(
        num_trial=20, t_min=MEP_WINDOW_START_MS, t_max=MEP_WINDOW_END_MS,
        ch=33, trigger_type_interest=TriggerType.STIMULUS,
    )
    update_dashboard = UpdateDashboard(dashboard, emg_connection)
    stopping = threading.Event()

    @ui.page('/')
    def index():
        create_page(dashboard, robot_config, message_emit, update_dashboard)

    def process_messages_loop():
        """Continuously process messages and update dashboard (non-UI work only)."""
        while not stopping.wait(0.1):
            try:
                message_handler.process_messages()

                if emg_connection.get_connection() and emg_connection.get_status():
                    dashboard.mep_sampling_rate = emg_connection.get_sampling_rate()
                    mep_history = list(emg_connection.get_triggered_window())
                    dashboard.update_mep_history(
                        mep_history, emg_connection.t_min, emg_connection.t_max,
                        dashboard.mep_sampling_rate,
                    )
                elif dashboard.get_all_state_mep():
                    dashboard.reset_all_state_mep()

                if dashboard.status_new_mep:
                    new_meps_only = [dashboard.mep_p2p_history_baseline[i] for i in dashboard.new_meps_index]
                    message_emit.send_mep_value(new_meps_only)

            except Exception:
                logger.exception("Error processing messages")

    processor = threading.Thread(target=process_messages_loop, daemon=True, name="MessageProcessor")

    def stop_services():
        stopping.set()
        if processor.is_alive():
            processor.join()
        emg_connection.stop()
        socket_client.disconnect()

    app.on_startup(socket_client.connect)
    app.on_startup(emg_connection.start)
    app.on_startup(processor.start)
    app.on_shutdown(stop_services)
    app.add_static_files('/static', str(STATIC_DIR))
    ui.run(
        port=NICEGUI_PORT,
        reload=False,
        show=False,
        title="TMS Dashboard",
        favicon="🧠",
    )


if __name__ == "__main__":
    main()
