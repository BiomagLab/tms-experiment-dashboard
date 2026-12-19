import socket
import struct
import time
import threading
from collections import deque

from tms_dashboard.constants import TriggerType, FrameType, JOIN_PORT, BUFFER_SIZE
from tms_dashboard.config import NEURONE_IP, NEURONE_PORT
from tms_dashboard.core.modules.emg_connection import EMGConnection

class neuroOne(EMGConnection):
    def __init__(self, num_trial: int, t_min, t_max, ch: int, trigger_type_interest: TriggerType):
        super().__init__(t_min, t_max)
        self.__sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.__sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.__sock.settimeout(0.1)  # Defined at 1.0s for a better responsivity
        self.__last_join_time = 0

        self.__connected = False
        self.__status_meansurament = False
        self.__buffer = deque(maxlen=100000)
        self.__lock = threading.Lock()
        self.__running = False
        self.__thread = None
        self.__first_sample_idx = None

        self.__num_channels = 0
        self.__sampling_rate = 0
        self.__pending_triggers = deque(maxlen=num_trial)
        self.__triggered_windows_data = deque(maxlen=num_trial)
        self.__completed_windows = 0
        self.__ch_index_in_bundle = 0
        self.__scale_factor = 0.1

        # UDP packets loss detection
        self.__last_seq_no = None
        self.__packets_lost = 0

        self.ch = ch
        self.trigger_type_interest = trigger_type_interest

        try:
            self.__sock.bind(('', NEURONE_PORT))
        except Exception as e:
            print(f"Failed to bind UDP port {NEURONE_PORT}: {e}")

    def start(self):
        if not self.__running:
            self.__running = True
            self.__thread = threading.Thread(target=self.__listen_loop, daemon=True)
            self.__thread.start()

    def stop(self):
        self.__running = False
        self.__close_connection()
        if self.__thread:
            self.__thread.join()

    def __listen_loop(self):
        self.__try_connect()
        while self.__running:
            try:
                data, addr = self.__sock.recvfrom(BUFFER_SIZE)
                if data:
                    frame_type = data[0]
                    if not self.__connected:
                        self.__connected = True
                        print("Connected to NeuroOne!")
                        continue
                    self.__process_pack(frame_type, data)
                    self.__update_triggered_window()

            except socket.timeout:
                if not self.__status_meansurament:
                    self.__try_connect()
                continue

            except Exception as e:
                time.sleep(1)

    def get_connection(self):
        return self.__connected

    def get_status(self):
        return self.__status_meansurament

    def __try_connect(self):
        current_time = time.time()
        if current_time - self.__last_join_time > 1.0:
            self.__send_join_packet()
            self.__last_join_time = current_time

    def __send_join_packet(self):
        """ Sends JOIN packet to unlock hardware streaming """
        join_packet = struct.pack('>B3x', FrameType.JOIN) # Type 128 + 3 bytes padding
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(join_packet, (NEURONE_IP, JOIN_PORT))
        except Exception as e:
            print(f"Error while sending JOIN packet: {e}")

    def __process_pack(self, frame_type, data):
        if frame_type == FrameType.MEASUREMENT_START:
            sampling_rate = struct.unpack('>I', data[4:8])[0]
            self.__num_channels = struct.unpack('>H', data[16:18])[0]
            offset = 18
            found_idx = None
            for i in range(self.__num_channels):
                phys_id = struct.unpack('>H', data[offset:offset+2])[0]
                if phys_id == self.ch:
                    found_idx = i
                offset += 2

            if found_idx is not None:
                type_byte = data[offset + found_idx]
                is_dc = (type_byte & 0x07) == 1
                is_tesla = ((type_byte >> 3) & 0x03) == 1
                if is_tesla:
                    if is_dc:
                        # Tesla DC: ~51 nV/bit
                        self.__scale_factor = 0.05125
                    else:
                        # Tesla AC: ~10.25 nV/bit
                        self.__scale_factor = 0.01025 * 2
                else:
                    # NeuroOne: ~100 nV/bit
                    divider = 100.0 if is_dc else 1.0
                    self.__scale_factor = 0.1 / divider

                with self.__lock:
                    self.__sampling_rate = sampling_rate
                    self.__first_sample_idx = None
                    self.__last_seq_no = None
                    self.__pending_triggers.clear()
                    self.__triggered_windows_data.clear()
                    self.__status_meansurament = True
                    self.__ch_index_in_bundle = found_idx
                    self.__buffer = deque(maxlen=self.__sampling_rate * 3000)

        elif frame_type == FrameType.SAMPLES:
            if self.__num_channels == 0: return
            seq_no = struct.unpack('>I', data[4:8])[0]
            sample_idx = struct.unpack('>Q', data[12:20])[0]
            num_bundles = struct.unpack('>H', data[10:12])[0]

            with self.__lock:
                if self.__last_seq_no is not None:
                    expected = (self.__last_seq_no + 1) % (2**32)
                    if seq_no != expected:
                        lost = (seq_no - expected) % (2**32)
                        self.__packets_lost += lost
                        print(f"{lost} UDP packet(s) lost! Accrued total: {self.__packets_lost}")

                self.__last_seq_no = seq_no

            offset = 28
            bytes_per_bundle = self.__num_channels * 3
            target_offset_in_bundle = self.__ch_index_in_bundle * 3

            with self.__lock:
                if self.__first_sample_idx is None:
                    self.__first_sample_idx = sample_idx

                for b in range(num_bundles):
                    pos = offset + (b * bytes_per_bundle) + target_offset_in_bundle
                    sample_raw = data[pos : pos + 3]
                    val_uV = int24_to_int32(sample_raw) * self.__scale_factor
                    self.__buffer.append(val_uV)

                    if len(self.__buffer) == self.__buffer.maxlen:
                        self.__first_sample_idx += 1


        elif frame_type == FrameType.MEASUREMENT_END:
            with self.__lock:
                self.__status_meansurament = False
                self.__num_channels = 0
                self.__sampling_rate = 0
                self.__connected = False
                self.__pending_triggers.clear()
                self.__first_sample_idx = None
            print("Disconnected from NeuroOne")

        elif frame_type == FrameType.TRIGGER:
            num_triggers = struct.unpack('>H', data[2:4])[0]
            offset = 8
            for _ in range(num_triggers):
                # Parsing 20 bytes trigger structure
                sample_idx = struct.unpack('>Q', data[offset+8:offset+16])[0]
                type_byte  = data[offset+16]
                trigger_code = data[offset+17]  # 8-bit trigger code (0-255)

                # Types extraction
                source_id = (type_byte >> 4) & 0x0F
                mode      = type_byte & 0x0F
                if mode == self.trigger_type_interest.value:
                    with self.__lock:
                        self.__pending_triggers.append({
                            'idx': sample_idx,
                            'code': trigger_code,
                        })
                        print(f"Trigger detected: {TriggerType(mode).name} (Code: {trigger_code}) in sample {sample_idx}")

                offset += 20

    def __update_triggered_window(self):
        with self.__lock:
            if self.__first_sample_idx is None: return

            n_pre = int(abs(self.t_min) * self.__sampling_rate)
            n_post = int(self.t_max * self.__sampling_rate)
            last_idx = self.__first_sample_idx + len(self.__buffer) - 1

            # Process triggers and mark which ones to remove
            triggers_to_remove = []

            for trig in self.__pending_triggers:
                end_sample = trig['idx'] + n_post
                if last_idx >= end_sample:
                    start_pos = (trig['idx'] - n_pre) - self.__first_sample_idx
                    end_pos = (trig['idx'] + n_post) - self.__first_sample_idx

                    if start_pos >= 0:
                        window = list(self.__buffer)[start_pos:end_pos]
                        self.__triggered_windows_data.append(window)
                        self.__completed_windows += 1
                        triggers_to_remove.append(trig)

            # Remove processed triggers
            for trig in triggers_to_remove:
                self.__pending_triggers.remove(trig)

    def get_triggered_window(self):
        return self.get_window_snapshot()[1]

    def get_window_snapshot(self):
        with self.__lock:
            if self.__connected and self.__status_meansurament and self.__running:
                return self.__completed_windows, list(self.__triggered_windows_data), self.__sampling_rate
            return self.__completed_windows, [], 0

    def get_sampling_rate(self):
        return self.__sampling_rate

    def get_statistics(self):
        """Returns connection stats for debugging."""
        with self.__lock:
            return {
                'packets_lost': self.__packets_lost,
                'pending_triggers': len(self.__pending_triggers),
                'captured_windows': len(self.__triggered_windows_data),
                'buffer_size': len(self.__buffer),
                'sampling_rate': self.__sampling_rate
            }

    def get_pick2pick(self):
        if self.__connected and self.__status_meansurament and self.__running:
            with self.__lock:
                list(self.__triggered_windows_data)
                return list(self.__triggered_windows_data)
        return []

    def __close_connection(self):
        self.__sock.close()
        if self.__connected:
            self.__connected = False
            print("Disconnected from NeuroOne")

def int24_to_int32(data_bytes):
    """
    Converts 3 bytes (int24 big-endian) to signed int32.
    Replicates C++ logic: (val[0]<<24 | val[1]<<16 | val[2]<<8) >> 8
    """
    # Builds value shifted to the left to preserve the signal in bit 31
    combined = (data_bytes[0] << 24) | (data_bytes[1] << 16) | (data_bytes[2] << 8)

    # In Python, we need to simulate the behavior of 32 bits arithmetic shift
    if combined & 0x80000000: # In the case signal bit (MSB) is active
        return (combined >> 8) - (1 << 24)
    else:
        return combined >> 8


if __name__ == '__main__':
    import matplotlib.pyplot as plt
    import numpy as np

    device = neuroOne(10, -0.01, 0.04, 33, TriggerType.STIMULUS)
    device.start()

    plt.ion()
    fig, ax = plt.subplots(figsize=(10, 6))

    try:
        while True:
            windows = device.get_triggered_window()
            if windows is not None and len(windows)>0:
                ax.clear()
                # Time is relative to the trigger at 0 s.
                time_axis = np.linspace(device.t_min, device.t_max, len(windows[0]))

                for i, win in enumerate(windows):
                    alpha = 0.3 if i < len(windows)-1 else 1.0  # Highlight the latest window
                    ax.plot(time_axis, win, alpha=alpha, label=f"Trial {i+1}" if i == len(windows)-1 else "")

                ax.axvline(0, color='red', linestyle='--', label='Trigger')
                ax.set_title(f"Captured windows: {len(windows)} - Channel {device.ch}")
                ax.set_xlabel("Time (s)")
                ax.set_ylabel("Amplitude (uV)")
                ax.grid(True)
                plt.draw()
                plt.pause(0.01)

            time.sleep(3)
    except KeyboardInterrupt:
        device.stop()
        print("Application stopped.")
