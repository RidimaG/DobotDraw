"""Dobot Nova 5 TCP client (CR-series TCP/IP protocol), standard library only.

Dashboard commands on port 29999, motion commands on port 30003. Cartesian
values are mm, rotations degrees. Responses are ASCII: "ErrorID,{...},Cmd();"
with ErrorID 0 meaning success. A simulation mode mocks everything so the full
app can be exercised with no robot attached.
"""

from __future__ import annotations

import socket
import threading
import time
from typing import List, Optional, Tuple


class RobotError(Exception):
    pass


def _parse(resp: str) -> Tuple[int, List[str]]:
    """Return (error_id, values) from 'ErrorID,{v1,v2},Cmd();'."""
    if "," not in resp:
        raise RobotError(f"Unexpected controller response: {resp!r}")
    head = resp.split(",", 1)[0].strip()
    try:
        error_id = int(head)
    except ValueError:
        raise RobotError(f"Unexpected controller response: {resp!r}")
    values: List[str] = []
    if "{" in resp and "}" in resp:
        inside = resp[resp.index("{") + 1:resp.index("}")].strip()
        if inside:
            values = [v.strip() for v in inside.split(",")]
    return error_id, values


class _Channel:
    """One framed TCP connection. Reads up to the ';' terminator per reply."""

    def __init__(self, ip: str, port: int, timeout: float):
        self.sock = socket.create_connection((ip, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.buf = b""
        self.lock = threading.Lock()

    def request(self, command: str) -> str:
        with self.lock:
            self.sock.sendall(command.encode("ascii"))
            while b";" not in self.buf:
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise RobotError("Connection closed by controller")
                self.buf += chunk
            line, _, self.buf = self.buf.partition(b";")
            return line.decode("ascii", "replace").strip()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class DobotClient:
    def __init__(self):
        self._dash: Optional[_Channel] = None
        self._move: Optional[_Channel] = None
        self.simulate = False
        self.connected = False

    # ---- lifecycle -------------------------------------------------------
    def connect(self, ip: str, dashboard_port: int = 29999,
                move_port: int = 30003, timeout: float = 5.0,
                simulate: bool = False) -> int:
        self.simulate = simulate
        if simulate:
            self.connected = True
            return -1
        self._dash = _Channel(ip, dashboard_port, timeout)
        # V4 controllers (Nova 5, DobotStudio Pro 4.x, system 2.0) serve BOTH
        # dashboard settings and motion commands (MovL, Sync) on port 29999 and
        # do NOT open the old V3 motion port 30003 (feedback moved to 30004+).
        # So route motion over the same 29999 channel.
        self._move = self._dash
        self.connected = True
        return self.robot_mode()

    def disconnect(self):
        if self._dash:
            self._dash.close()
        if self._move:
            self._move.close()
        self._dash = self._move = None
        self.connected = False

    # ---- command plumbing ------------------------------------------------
    def _dashboard(self, cmd: str) -> List[str]:
        if self.simulate:
            return ["5"] if cmd.lower().startswith("robotmode") else []
        if not self._dash:
            raise RobotError("Not connected")
        err, values = _parse(self._dash.request(cmd))
        if err != 0:
            raise RobotError(f"Controller error {err} for {cmd}")
        return values

    def _motion(self, cmd: str) -> List[str]:
        if self.simulate:
            return []
        if not self._move:
            raise RobotError("Not connected")
        err, values = _parse(self._move.request(cmd))
        if err != 0:
            raise RobotError(f"Controller error {err} for {cmd}")
        return values

    # ---- dashboard (29999) ----------------------------------------------
    def enable(self):
        self._dashboard("EnableRobot()")

    def disable(self):
        self._dashboard("DisableRobot()")

    def clear_error(self):
        self._dashboard("ClearError()")

    def set_speed_factor(self, percent: int):
        self._dashboard(f"SpeedFactor({max(1, min(100, int(percent)))})")

    def robot_mode(self) -> int:
        values = self._dashboard("RobotMode()")
        try:
            return int(values[0]) if values else -1
        except ValueError:
            return -1

    def emergency_stop(self):
        try:
            self._dashboard("EmergencyStop()")
        except RobotError:
            pass

    # ---- motion (30003) --------------------------------------------------
    def movl(self, x: float, y: float, z: float,
             rx: float, ry: float, rz: float, user: int = 0, tool: int = 0):
        # V4 protocol: MovL(pose={X,Y,Z,Rx,Ry,Rz},user=..,tool=..)
        cmd = ("MovL(pose={%.3f,%.3f,%.3f,%.3f,%.3f,%.3f},user=%d,tool=%d)"
               % (x, y, z, rx, ry, rz, user, tool))
        self._motion(cmd)

    def sync(self, timeout: float = 180.0):
        """Block until the arm is idle again.

        This V4 firmware rejects Sync() (-10000), so we poll RobotMode():
        5 = idle (done), 7 = running, 9 = error.
        """
        if self.simulate:
            return
        time.sleep(0.25)  # give the queued motion a moment to start
        start = time.time()
        while time.time() - start < timeout:
            m = self.robot_mode()
            if m == 5:
                return
            if m == 9:
                raise RobotError("Robot entered an error state during motion")
            time.sleep(0.1)
        raise RobotError("Timed out waiting for motion to complete")


def describe_mode(code: int) -> str:
    return {
        -1: "Simulated", 1: "Initialising", 2: "Brake released", 3: "Reserved",
        4: "Disabled", 5: "Enabled (idle)", 6: "Backdrive", 7: "Running",
        8: "Recording", 9: "Error", 10: "Paused", 11: "Jogging",
    }.get(code, f"Unknown ({code})")
