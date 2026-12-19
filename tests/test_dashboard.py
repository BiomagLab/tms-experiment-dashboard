import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from nicegui import app
from nicegui.testing import User, user_simulation

ROOT = Path(__file__).resolve().parents[1]


class DashboardTest(IsolatedAsyncioTestCase):
    async def test_sessions_share_acquisition_but_keep_separate_dialogs(self):
        with (
            patch.object(sys, 'path', [str(ROOT / 'src'), *sys.path]),
            patch.object(app.storage, 'clear'),  # Keep local dashboard storage intact.
            patch('tms_dashboard.nicegui_app.run.neuroOne') as device,
            patch('tms_dashboard.nicegui_app.run.SocketClient') as relay,
        ):
            device.return_value.get_connection.return_value = False
            relay.return_value.get_buffer.return_value = []
            async with user_simulation(main_file=ROOT / 'main.py') as first:
                second = User(first.http_client)
                first_client = await first.open('/')
                second_client = await second.open('/')
                device.return_value.start.assert_called_once()
                relay.return_value.connect.assert_called_once()

                relay.return_value.get_buffer.return_value = [{'topic': 'Tracker fiducials set', 'data': {}}]
                await first.should_see('radio_button_checked', retries=10)
                await second.should_see('radio_button_checked', retries=10)
                first.find('Experiment Description').click()
                await first.should_see('Experiment Configuration')
                await second.should_not_see('Experiment Configuration')

                first_client.delete()
                relay.return_value.get_buffer.return_value = [{'topic': 'Reset tracker fiducials', 'data': {}}]
                await second.should_not_see('radio_button_checked', retries=20)
                second_client.delete()

            device.return_value.stop.assert_called_once()
            relay.return_value.disconnect.assert_called_once()
