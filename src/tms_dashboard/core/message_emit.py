import logging

from tms_dashboard.constants import BrainTargetModel

class Message2Server():
    def __init__(self, socket_client, dashboard):
        self.__socket_client = socket_client
        self.dashboard = dashboard        

    def __send_message2navigation(self, topic: str, data: dict = None):
        payload = {'topic': topic, 'data': {} if data is None else dict(data)}
        success = self.__socket_client.emit_event('from_robot', payload)
        return success
    
    def __send_message2robot(self, topic: str, data: dict = None):
        payload = {'topic': topic, 'data': {} if data is None else dict(data)}
        success = self.__socket_client.emit_event('from_neuronavigation', payload)
        return success

    def toggle_navigation(self):
        """Request a toggle; the received navigation status confirms the change."""
        return self.__send_message2navigation(
            topic="Press start navigation button",
            data={'pressed': not self.dashboard.navigation_button_pressed},
        )

    def create_marker(self):
        return self.__send_message2navigation(topic='Create marker')
    
    def _toggle_robot(self, key, current, send, topic, field="pressed"):
        self.check_robot_connection()
        if not self.dashboard.robot_set:
            return False
        # The relay skips the sender. Keep the next click reversible without an echo.
        requests = self.dashboard.robot_requests
        previous = requests.get(key)
        requested = not requests.get(key, current)
        requests[key] = requested
        if send(topic, {field: requested}):
            return True
        if requests.get(key) is requested:
            if previous is None:
                requests.pop(key)
            else:
                requests[key] = previous
        return False

    def free_drive_robot(self):
        return self._toggle_robot(
            "free_drive", False, self.__send_message2robot, "Neuronavigation to Robot: Set free drive", "set"
        )

    def move_upward_robot(self):
        return self._toggle_robot(
            "away", self.dashboard.move_upward_robot_pressed, self.__send_message2navigation, "Press move away button"
        )

    def request_invesalius_mesh(self):
        # InVesalius stops and restarts navigation when publishing surfaces.
        if not self.dashboard.navigation_button_pressed:
            return False
        return self.__send_message2navigation(topic='Publish surface')

    def active_robot(self):
        return self._toggle_robot(
            "tracking", self.dashboard.active_robot_pressed, self.__send_message2navigation, "Press robot button"
        )

    def check_robot_connection(self):
        self.__send_message2robot(topic="Neuronavigation to Robot: Check connection robot")

    def send_mep_value(self, meps: list):
        if meps and self.dashboard.target_set and self.dashboard.at_target:
            targets = []
            for mep in meps:
                target = BrainTargetModel()
                target.mep = mep
                targets.append(target.to_dict())
            
            if not self.__send_message2navigation(topic="Set brain targets", data={'brain_targets': targets}):
                logging.getLogger(__name__).warning("Failed to send %d MEP values", len(targets))

    def request_robot_config(self):
        self.check_robot_connection()
        self.__send_message2robot(topic="Neuronavigation to Robot: Request config")
        self.__send_message2robot(topic="Dashboard to Robot: Request pid factors")
    
    def send_robot_config(self, robot_config):
        """Sends robot configuration to the robot control system.
        
        Args:
            robot_config: RobotConfigState instance with configuration parameters
            
        Returns:
            bool: True if message was sent successfully
        """
        self.__send_message2robot(
            topic='Neuronavigation to Robot: Update config', 
            data=robot_config.to_dict()
        )

        pids_factors = {"translations": [
                                        robot_config.pid_x.to_dict(),
                                        robot_config.pid_y.to_dict(),
                                        robot_config.pid_z.to_dict()
                                        ],
                        "rotations": [
                                        robot_config.pid_rx.to_dict(),
                                        robot_config.pid_ry.to_dict(),
                                        robot_config.pid_rz.to_dict(),
                                        ]}
        self.__send_message2robot(
            topic='Neuronavigation to Robot: Update robot control pid factors', 
            data=pids_factors
        )

        return True

