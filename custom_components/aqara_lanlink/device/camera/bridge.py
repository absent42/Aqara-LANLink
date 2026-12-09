"""go2rtc exec bridge: stdin audio -> Aqara camera speaker.

This script is spawned by go2rtc as an exec source with backchannel enabled.
go2rtc pipes G.711 A-law audio (8kHz, mono) from the browser's microphone
to this script's stdin. The script encodes it to AAC-LC ADTS, manages the
Aqara TCP control session, and sends frames to the camera via UDP RTP.

go2rtc invokes this as a script, not a module: exec.Command does not support
shell syntax, so PYTHONPATH cannot be set. Running a file as a script makes
Python prepend the file's own directory (the integration's device/camera/
package directory) to sys.path. Two consequences are handled at the top of
this file, before any other import:

  - A sibling module whose name matches a stdlib module (e.g. the stdlib
    `numbers` module) would shadow it on a bare `import`, crashing unrelated
    imports. The script directory is removed from sys.path defensively.
  - The bridge must NOT import the `custom_components.aqara_lanlink` package:
    that runs the integration's __init__.py chain (Home Assistant, the hub
    coordinator, the cloud client) which the bridge does not need and which
    is slow and fragile to import outside the HA runtime. Instead the three
    pure-Python modules it depends on (const, protocol, encoder) are loaded
    directly from disk into a private, self-contained package.

go2rtc stream config example (written automatically by the integration):
  streams:
    aqara_lanlink_10_1_20_150:
      - rtsp://user:pass@CAMERA_IP:8554/ch1
      - "ffmpeg:aqara_lanlink_10_1_20_150#video=copy#audio=opus#audio=copy"
      - "exec:/usr/local/bin/python3 /config/custom_components/aqara_lanlink/device/camera/bridge.py CAMERA_IP#backchannel=1#audio=pcma/8000#killsignal=15#killtimeout=10"

The session, pacing and shutdown logic below is kept in step with the Aqara
Camera 2-Way Audio integration's bridge; port fixes between the two.
"""

from __future__ import annotations

import os
import sys

# --- sys.path hygiene -------------------------------------------------------
# Running a file as a script puts its own directory on sys.path. For this file
# that is the integration's device/camera/ package directory, whose modules
# would shadow same-named stdlib modules on a bare `import`. Remove it before
# importing anything else. The dependency island below loads what the bridge
# needs from disk explicitly, so the directory is not needed on sys.path.
_SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path[:] = [
    p for p in sys.path if os.path.realpath(p or os.getcwd()) != _SCRIPT_DIR
]

import importlib.util  # noqa: E402
import logging  # noqa: E402
import secrets  # noqa: E402
import select  # noqa: E402
import signal  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402

_LOGGER = logging.getLogger(__name__)


# --- dependency island ------------------------------------------------------
# Load const/protocol/encoder straight from disk as a self-contained package,
# without importing `custom_components.aqara_lanlink` (which would pull in Home
# Assistant). The modules are pure Python and import only the stdlib and each
# other; loading them by file path keeps this subprocess tiny and robust.
_DEPS_PACKAGE = "_aqara_bridge_deps"


def _load_camera_modules() -> types.SimpleNamespace:
    """Load const, protocol and encoder as an isolated package, no HA imports.

    The modules use relative imports (`from .const import ...`), so they are
    registered under a private package name in dependency order; each is in
    sys.modules before the next one that imports it is executed.
    """
    package = types.ModuleType(_DEPS_PACKAGE)
    package.__path__ = [_SCRIPT_DIR]
    package.__package__ = _DEPS_PACKAGE
    sys.modules[_DEPS_PACKAGE] = package

    loaded: dict[str, types.ModuleType] = {}
    for name in ("const", "protocol", "encoder"):  # dependency order matters
        qualified = f"{_DEPS_PACKAGE}.{name}"
        spec = importlib.util.spec_from_file_location(
            qualified, os.path.join(_SCRIPT_DIR, f"{name}.py")
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[qualified] = module
        spec.loader.exec_module(module)
        setattr(package, name, module)
        loaded[name] = module
    return types.SimpleNamespace(**loaded)


_deps = _load_camera_modules()

AAC_FRAME_SAMPLES = _deps.const.AAC_FRAME_SAMPLES
AUDIO_PORT = _deps.const.AUDIO_PORT
CONTROL_PORT = _deps.const.CONTROL_PORT
FRAME_DURATION = _deps.const.FRAME_DURATION
HEARTBEAT_INTERVAL = _deps.const.HEARTBEAT_INTERVAL
RTP_PAYLOAD_TYPE = _deps.const.RTP_PAYLOAD_TYPE
TCP_CONNECT_TIMEOUT = _deps.const.TCP_CONNECT_TIMEOUT
TYPE_ACK = _deps.const.TYPE_ACK
TYPE_HEARTBEAT = _deps.const.TYPE_HEARTBEAT
TYPE_START_VOICE = _deps.const.TYPE_START_VOICE
TYPE_STOP_VOICE = _deps.const.TYPE_STOP_VOICE

ControlPacketBuffer = _deps.protocol.ControlPacketBuffer
build_packet = _deps.protocol.build_packet
build_rtp_header = _deps.protocol.build_rtp_header

AACEncoder = _deps.encoder.AACEncoder

# The entry point below selects PCMA/8kHz: 256 bytes is 32ms of input.
# Output AAC frames still contain 1024 samples at 16kHz (64ms).
STDIN_CHUNK_SIZE = 256

# How often the stdin wait wakes up to notice a control session that died
# while go2rtc was sending no audio.
STDIN_POLL_INTERVAL = 0.5

# Pacing may send late frames back to back to absorb encoder jitter, but a
# larger lag means input paused; restart the schedule instead of bursting.
MAX_PACING_LAG = 0.25


class FramePacer:
    """Hold frames to real-time rate, restarting the schedule after a pause."""

    def __init__(self) -> None:
        self._next_send = 0.0  # the schedule starts at the first frame

    def wait(self) -> None:
        """Block until the next frame is due."""
        now = time.monotonic()
        if now < self._next_send:
            time.sleep(self._next_send - now)
        elif now - self._next_send > MAX_PACING_LAG:
            # First frame, or input resumed after a pause: start a new
            # schedule rather than bursting the backlog to catch up.
            self._next_send = now
        self._next_send += FRAME_DURATION


class BridgeSession:
    """Synchronous Aqara talk session for the go2rtc exec bridge."""

    def __init__(self, camera_ip: str) -> None:
        self._camera_ip = camera_ip
        self._session_ts = int(time.time() * 1000)
        self._ssrc = secrets.randbelow(2**31 - 1) + 1
        self._seq_num = 0
        self._tcp_sock: socket.socket | None = None
        self._udp_sock: socket.socket | None = None
        self._heartbeat_thread: threading.Thread | None = None
        self._running = False
        self._stop_event = threading.Event()
        self._received = ControlPacketBuffer()
        self._stop_allowed = False

    @property
    def active(self) -> bool:
        """Read the current session state, including heartbeat failures."""
        return bool(self._running and self._tcp_sock and self._udp_sock)

    def _receive_packet(self, deadline: float) -> dict:
        """Return the next valid control packet, accumulating TCP fragments.

        Coalesced packets stay buffered for the next call. Garbage, corrupt
        packets and unknown types are skipped, so only a closed socket
        (ConnectionError) or the deadline (TimeoutError) ends the wait.
        """
        while True:
            parsed = self._received.pop()
            if parsed is not None:
                return parsed
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Control ACK timeout")
            # close() may clear the attribute from another thread; a local
            # reference turns that into an OSError instead of AttributeError.
            sock = self._tcp_sock
            if sock is None:
                raise ConnectionError("Control socket closed")
            sock.settimeout(remaining)
            data = sock.recv(1024)
            if not data:
                raise ConnectionError("Camera closed control connection")
            self._received.feed(data)

    def _discard_stale_replies(self) -> None:
        """Drop late replies to earlier requests that already timed out.

        _request_ack takes the first ACK it sees, so a reply that arrived
        after its own request gave up would otherwise answer the next one.
        """
        sock = self._tcp_sock
        if sock is None:
            raise ConnectionError("Control socket closed")
        self._received.clear()
        sock.setblocking(False)
        try:
            while True:
                if not sock.recv(1024):
                    raise ConnectionError("Camera closed control connection")
        except BlockingIOError:
            pass
        finally:
            sock.settimeout(TCP_CONNECT_TIMEOUT)

    def _send_heartbeat(self) -> bool:
        """Send one heartbeat and match it only against its own ACK."""
        self._discard_stale_replies()
        return self._request_ack(TYPE_HEARTBEAT)

    def _request_ack(self, packet_type: int) -> bool:
        """Wait for one complete ACK within a single bounded deadline."""
        sock = self._tcp_sock
        if sock is None:
            raise ConnectionError("Control socket closed")
        if packet_type == TYPE_START_VOICE:
            # Arm before sendall: SIGTERM/partial writes may follow acceptance.
            self._stop_allowed = True
        sock.sendall(build_packet(packet_type, self._session_ts))
        deadline = time.monotonic() + TCP_CONNECT_TIMEOUT
        while True:
            parsed = self._receive_packet(deadline)
            if parsed["type"] != TYPE_ACK:
                continue
            if parsed["value"] != 0:
                if packet_type == TYPE_START_VOICE:
                    # Explicit refusal must not stop another user's call.
                    self._stop_allowed = False
                return False
            return True

    def connect(self) -> bool:
        """Open TCP control session and UDP audio socket."""
        self.close()
        self._stop_event = threading.Event()
        self._received.clear()
        self._session_ts = int(time.time() * 1000)
        self._seq_num = 0
        self._ssrc = secrets.randbelow(2**31 - 1) + 1
        try:
            self._tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._tcp_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._tcp_sock.settimeout(TCP_CONNECT_TIMEOUT)
            self._tcp_sock.connect((self._camera_ip, CONTROL_PORT))

            self._udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

            if not self._request_ack(TYPE_START_VOICE):
                _LOGGER.error("Voice session rejected")
                self.close()
                return False

            self._running = True
            # The thread keeps this session's event, so a later connect()
            # cannot hand a straggling thread a fresh, unset one.
            self._heartbeat_thread = threading.Thread(
                target=self._heartbeat_loop, args=(self._stop_event,), daemon=True
            )
            self._heartbeat_thread.start()
            return True

        except (OSError, TimeoutError) as err:
            _LOGGER.error("Connect failed: %s", err)
            self.close()
            return False

    def send_audio_frame(self, aac_frame: bytes) -> None:
        """Send an AAC-ADTS frame via RTP UDP.

        Raises ConnectionError once the session has ended, so no caller can
        silently drop audio into a dead session.
        """
        if not self.active:
            raise ConnectionError("Voice session is no longer active")
        ts = self._seq_num * AAC_FRAME_SAMPLES
        header = build_rtp_header(RTP_PAYLOAD_TYPE, ts, self._ssrc, self._seq_num)
        self._seq_num += 1
        self._udp_sock.sendto(header + aac_frame, (self._camera_ip, AUDIO_PORT))

    def close(self) -> None:
        """Send STOP_VOICE and close sockets."""
        self._running = False
        self._stop_event.set()
        if self._tcp_sock:
            try:
                # Wake recv() before joining, keeping writes available for STOP.
                self._tcp_sock.shutdown(socket.SHUT_RD)
            except OSError:
                pass
        thread, self._heartbeat_thread = self._heartbeat_thread, None
        if thread and thread.is_alive():
            thread.join(timeout=2)
            if thread.is_alive() and self._tcp_sock:
                # Still blocked in sendall: the send buffer is full, so STOP
                # could not get out either. Shut down writes to unblock it
                # before the socket is torn down underneath the thread.
                _LOGGER.warning("Heartbeat thread did not stop, forcing socket shutdown")
                try:
                    self._tcp_sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                thread.join(timeout=1)
        if self._tcp_sock:
            try:
                if self._stop_allowed:
                    # Shutdown budget: joins <=3s, STOP <=1s, encoder <=3s.
                    self._tcp_sock.settimeout(1)
                    self._tcp_sock.sendall(build_packet(TYPE_STOP_VOICE, self._session_ts))
            except OSError:
                pass
            try:
                self._tcp_sock.close()
            except OSError:
                pass
            self._tcp_sock = None
        self._stop_allowed = False
        if self._udp_sock:
            try:
                self._udp_sock.close()
            except OSError:
                pass
            self._udp_sock = None

    def _heartbeat_loop(self, stop_event: threading.Event) -> None:
        """Send heartbeats every 5s until stop_event is set or the camera fails."""
        failures = 0
        while not stop_event.wait(timeout=HEARTBEAT_INTERVAL):
            try:
                if self._send_heartbeat():
                    failures = 0
                    continue
                failures += 1
            except TimeoutError:
                failures += 1
            except OSError as err:
                # Errors after close() are expected and must not touch the
                # state of whatever session replaced this one.
                if not stop_event.is_set():
                    _LOGGER.error("Control connection lost: %s", err)
                    self._running = False
                return
            if failures > 5:
                if not stop_event.is_set():
                    _LOGGER.error("Heartbeat failed %d times, closing", failures)
                    self._running = False
                return


def main() -> None:
    """Entry point for go2rtc exec bridge."""
    level_name = os.environ.get("AQARA_BRIDGE_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    if len(sys.argv) < 2:
        print(
            "Usage: python3 bridge.py CAMERA_IP",
            file=sys.stderr,
        )
        sys.exit(1)

    camera_ip = sys.argv[1]
    session = BridgeSession(camera_ip)
    encoder = None
    pacer = FramePacer()
    total_frames = 0

    def _send_paced(frame: bytes) -> None:
        """Send a frame, sleeping if ahead of real-time schedule."""
        nonlocal total_frames
        pacer.wait()
        session.send_audio_frame(frame)
        total_frames += 1

    first_stdin = True
    first_frame = True
    first_input_time = 0.0
    previous_sigterm = None
    try:
        # All resource acquisition is inside the cleanup scope, including the
        # handshake and encoder construction. Before this handler no sockets
        # or subprocesses exist.
        previous_sigterm = signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        _LOGGER.info("Bridge starting for %s", camera_ip)
        if not session.connect():
            sys.exit(1)
        encoder = AACEncoder(input_format="alaw")
        encoder.start()
        _LOGGER.info("Encoding pipeline active, reading PCMA/8kHz from stdin")
        stdin_fd = sys.stdin.fileno()
        while True:
            # A blocking read would never notice the heartbeat thread ending
            # the session while go2rtc sends no audio, leaving the bridge
            # alive with a dead session, so wake up periodically to check.
            ready, _, _ = select.select([stdin_fd], [], [], STDIN_POLL_INTERVAL)
            if not session.active:
                raise ConnectionError("Voice session is no longer active")
            if not ready:
                continue
            pcm_data = os.read(stdin_fd, STDIN_CHUNK_SIZE)
            if not pcm_data:
                _LOGGER.info("stdin EOF, flushing encoder")
                break
            if first_stdin:
                first_input_time = time.monotonic()
                _LOGGER.info("First stdin data received (%d bytes)", len(pcm_data))
                first_stdin = False
            frames = encoder.write_pcm(pcm_data)
            for frame in frames:
                if first_frame:
                    _LOGGER.info("First AAC frame produced (encoder latency: %.0fms)",
                                 (time.monotonic() - first_input_time) * 1000)
                    first_frame = False
                _send_paced(frame)

        # Flush remaining frames from encoder buffer
        remaining = encoder.flush()
        for frame in remaining:
            _send_paced(frame)
        _LOGGER.info("Sent %d audio frames total", total_frames)

    except KeyboardInterrupt:
        _LOGGER.info("Interrupted, stopping")
    except (OSError, RuntimeError) as err:
        _LOGGER.error("Bridge stopped after audio/control failure: %s", err)
        sys.exit(1)
    finally:
        # Repeated cancellation must not interrupt STOP or subprocess reaping.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        # Release the camera before waiting for the encoder subprocess.
        try:
            session.close()
        finally:
            try:
                if encoder is not None:
                    encoder.stop()
            finally:
                if previous_sigterm is not None:
                    signal.signal(signal.SIGTERM, previous_sigterm)
        _LOGGER.info("Bridge stopped")


if __name__ == "__main__":
    main()
