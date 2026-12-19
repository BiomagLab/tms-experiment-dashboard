"""BrainVision Recorder RDA float32 acquisition over TCP."""

import logging
import math
import socket
import struct
import threading
from collections import deque

import numpy as np

from tms_dashboard.core.modules.emg_connection import EMGConnection

logger = logging.getLogger(__name__)
RDA_GUID = bytes.fromhex('8e45584396c9864caf4a98bbf6c91450')
# Reject corrupt lengths before allocating a message body.
MAX_MESSAGE_SIZE = 64 * 1024 * 1024


class BrainProductsConnection(EMGConnection):
    def __init__(self, host: str, num_trial: int, t_min: float, t_max: float,
                 channel: str, tms_markers: tuple[str, ...], port: int = 51244):
        super().__init__(t_min, t_max)
        if not math.isfinite(t_min) or not math.isfinite(t_max) or not t_min < 0 < t_max:
            raise ValueError('EMG window limits must be finite, with t_min < 0 < t_max.')
        if num_trial <= 0 or not 1 <= port <= 65535:
            raise ValueError('Trial count must be positive and the TCP port must be valid.')
        if not host.strip() or not channel.strip() or not tms_markers:
            raise ValueError('Recorder host, EMG channel and TMS markers are required.')
        self.host = host
        self.port = port
        self.channel = channel
        self._markers = {marker.strip().casefold() for marker in tms_markers}
        if '' in self._markers:
            raise ValueError('TMS marker descriptions must not be empty.')

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self._sock = None
        self._connected = False
        self._measuring = False
        self._sampling_rate = 0.0
        self._windows = deque(maxlen=num_trial)
        self._reset_measurement()

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._listen_loop, daemon=True, name='BrainProductsRDA')
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # The peer may already have closed the connection.
        if self._thread is not None:
            self._thread.join()

    def get_connection(self) -> bool:
        with self._lock:
            return self._connected

    def get_status(self) -> bool:
        with self._lock:
            return self._measuring

    def get_sampling_rate(self) -> float:
        with self._lock:
            return self._sampling_rate

    def get_triggered_window(self) -> list[list[float]]:
        with self._lock:
            if not self._connected or not self._measuring or self._stop_event.is_set():
                return []
            return [window.copy() for window in self._windows]

    def _reset_measurement(self):
        self._channel_count = 0
        self._channel_index = 0
        self._resolution = 0.0
        self._n_pre = self._n_post = 0
        self._chunks = deque()
        self._buffer_start = self._stream_end = 0
        self._pending = []
        self._last_block = None
        with self._lock:
            self._measuring = False
            self._sampling_rate = 0.0
            self._windows.clear()

    def _listen_loop(self):
        while not self._stop_event.is_set():
            try:
                with socket.create_connection((self.host, self.port), timeout=1.0) as sock:
                    with self._lock:
                        self._sock = sock
                        self._connected = True
                    logger.info('Connected to BrainVision Recorder at %s:%s', self.host, self.port)
                    while not self._stop_event.is_set():
                        header = self._recv_exact(sock, 24)
                        size, message_type = struct.unpack_from('<II', header, 16)
                        if header[:16] != RDA_GUID or not 24 <= size <= MAX_MESSAGE_SIZE:
                            raise ValueError('Invalid RDA message header or size.')
                        raw = self._recv_exact(sock, size - 24)
                        if message_type == 1:
                            self._process_start(raw)
                        elif message_type == 4:
                            self._process_data(raw)
                        elif message_type == 3:
                            self._reset_measurement()
                            logger.info('BrainVision Recorder stopped acquisition.')
                        elif message_type == 2:
                            raise ValueError('RDA int16 is unsupported; use the float32 port (51244).')
            except (OSError, ValueError, struct.error) as error:
                if not self._stop_event.is_set():
                    logger.warning('BrainVision RDA stream interrupted: %s', error)
            finally:
                with self._lock:
                    self._sock = None
                    self._connected = False
                self._reset_measurement()
            self._stop_event.wait(1.0)

    def _recv_exact(self, sock, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            if self._stop_event.is_set():
                raise ConnectionError('RDA acquisition stopped.')
            try:
                part = sock.recv(size - len(data))
            except socket.timeout:
                continue  # Keep partial TCP frames across read timeouts.
            if not part:
                raise ConnectionError('The RDA server closed the connection.')
            data.extend(part)
        return bytes(data)

    def _process_start(self, raw: bytes):
        if len(raw) < 12:
            raise ValueError('Truncated RDA Start message.')
        count, interval_us = struct.unpack_from('<Id', raw)
        names_offset = 12 + 8 * count
        if count == 0 or len(raw) <= names_offset or not math.isfinite(interval_us) or interval_us <= 0:
            raise ValueError('Invalid RDA channel count, sampling interval or channel names.')
        names_raw = raw[names_offset:].split(b'\x00')
        if len(names_raw) != count + 1 or names_raw[-1] != b'':
            raise ValueError('RDA Start must contain one null-terminated name per channel.')
        names = [name.decode('utf-8', errors='replace') for name in names_raw[:-1]]
        matches = [index for index, name in enumerate(names) if name.casefold() == self.channel.casefold()]
        if len(matches) != 1:
            raise ValueError(f'EMG channel {self.channel!r} is missing or ambiguous. Available: {names}')
        index = matches[0]
        resolution = struct.unpack_from('<d', raw, 12 + 8 * index)[0]
        sampling_rate = 1e6 / interval_us
        if not math.isfinite(resolution) or resolution <= 0 or not math.isfinite(sampling_rate):
            raise ValueError('Invalid RDA channel resolution or sampling rate.')
        n_pre = round(-self.t_min * sampling_rate)
        n_post = round(self.t_max * sampling_rate)
        if n_pre < 1 or n_post < 1:
            raise ValueError('The EMG window needs at least one sample on each side of the trigger.')

        self._reset_measurement()
        self._channel_count = count
        self._channel_index = index
        self._resolution = resolution
        self._n_pre, self._n_post = n_pre, n_post
        with self._lock:
            self._sampling_rate = sampling_rate
            self._measuring = True
        logger.info('BrainVision RDA: %g Hz, channel %s, resolution %g uV, markers %s',
                    sampling_rate, names[index], resolution, sorted(self._markers))

    def _process_data(self, raw: bytes):
        if not self._channel_count or len(raw) < 12:
            raise ValueError('RDA data arrived without a Start message or has a truncated header.')
        block, points, marker_count = struct.unpack_from('<III', raw)
        if self._last_block is not None and block != (self._last_block + 1) % (2**32):
            raise ValueError(f'RDA block discontinuity: {self._last_block} -> {block}; discarding epochs.')
        data_end = 12 + 4 * points * self._channel_count
        if points == 0 or data_end > len(raw):
            raise ValueError('Empty or truncated RDA data block.')
        all_data = np.frombuffer(raw, dtype='<f4', count=points * self._channel_count, offset=12)
        # RDA channel resolutions convert the transmitted values to microvolts.
        selected = all_data.reshape(points, self._channel_count)[:, self._channel_index].astype(float)
        selected *= self._resolution
        if not np.isfinite(selected).all():
            raise ValueError('The RDA EMG channel contains non-finite samples.')

        offset = data_end
        markers = []
        for _ in range(marker_count):
            if offset + 16 > len(raw):
                raise ValueError('Truncated RDA marker header.')
            size, position, _length, channel = struct.unpack_from('<IIIi', raw, offset)
            if size < 18 or offset + size > len(raw) or position >= points:
                raise ValueError('Invalid RDA marker size or sample position.')
            if channel < -1 or channel >= self._channel_count:
                raise ValueError('Invalid RDA marker channel.')
            fields = raw[offset + 16:offset + size].split(b'\x00')
            if len(fields) != 3 or fields[-1] != b'':
                raise ValueError('RDA markers must contain null-terminated type and description strings.')
            description = fields[1].decode('utf-8', errors='replace')
            if description.strip().casefold() in self._markers:
                markers.append(self._stream_end + position)
            offset += size
        if offset != len(raw):
            raise ValueError('Unexpected trailing bytes in the RDA data block.')

        self._last_block = block
        self._chunks.append(selected)
        self._stream_end += points
        for sample in sorted(markers):
            if sample - self._n_pre >= self._buffer_start:
                self._pending.append(sample)
            else:
                logger.warning('Discarding TMS marker at sample %s: incomplete pre-trigger data.', sample)

        waiting = []
        completed = []
        for sample in self._pending:
            if sample + self._n_post <= self._stream_end:
                completed.append(self._slice(sample - self._n_pre, sample + self._n_post).tolist())
            else:
                waiting.append(sample)
        self._pending = waiting
        with self._lock:
            self._windows.extend(completed)

        retain_from = self._stream_end - self._n_pre
        if self._pending:
            retain_from = min(retain_from, min(self._pending) - self._n_pre)
        while self._chunks and self._buffer_start + len(self._chunks[0]) <= retain_from:
            self._buffer_start += len(self._chunks.popleft())

    def _slice(self, start: int, end: int) -> np.ndarray:
        if start < self._buffer_start or end > self._stream_end:
            raise ValueError('The requested EMG window crosses missing data.')
        parts = []
        position = self._buffer_start
        for chunk in self._chunks:
            next_position = position + len(chunk)
            if next_position > start and position < end:
                parts.append(chunk[max(start, position) - position:min(end, next_position) - position])
            position = next_position
            if position >= end:
                break
        return np.concatenate(parts)
