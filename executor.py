"""Execution manager: plots a planned path on the Nova 5 in a background thread.

Per stroke: pen-up travel to the start, pen down, draw, pen up, then Sync() to
wait for the queued motion to finish. Pause/stop are checked at stroke
boundaries. The paper->robot transform uses the calibration settings.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Dict, List, Optional

from .robot import DobotClient, RobotError


def to_robot(calib: Dict, px: float, py: float):
    lx = -px if calib.get("flip_x") else px
    ly = -py if calib.get("flip_y") else py
    t = math.radians(float(calib.get("theta_deg", 0)))
    c, s = math.cos(t), math.sin(t)
    x = float(calib.get("origin_x_mm", 0)) + lx * c - ly * s
    y = float(calib.get("origin_y_mm", 0)) + lx * s + ly * c
    return x, y


def pentip_to_flange(calib: Dict, x: float, y: float, z: float):
    """Convert a desired PEN-TIP position (robot base frame) to the FLANGE
    target, given the fixed drawing orientation and the pen tool offset
    (software TCP). Uses the ZYX Euler convention: R = Rz*Ry*Rx.

    flange = pentip - R(orientation) . tcp_offset
    """
    tx = float(calib.get("tcp_x_mm", 0.0))
    ty = float(calib.get("tcp_y_mm", 0.0))
    tz = float(calib.get("tcp_z_mm", 0.0))
    if tx == 0.0 and ty == 0.0 and tz == 0.0:
        return x, y, z
    a = math.radians(float(calib.get("rx_deg", 180)))
    b = math.radians(float(calib.get("ry_deg", 0)))
    c = math.radians(float(calib.get("rz_deg", 0)))
    ca, sa = math.cos(a), math.sin(a)
    cb, sb = math.cos(b), math.sin(b)
    cc, sc = math.cos(c), math.sin(c)
    # R = Rz(c) @ Ry(b) @ Rx(a)
    r00 = cc * cb
    r01 = cc * sb * sa - sc * ca
    r02 = cc * sb * ca + sc * sa
    r10 = sc * cb
    r11 = sc * sb * sa + cc * ca
    r12 = sc * sb * ca - cc * sa
    r20 = -sb
    r21 = cb * sa
    r22 = cb * ca
    rtx = r00 * tx + r01 * ty + r02 * tz
    rty = r10 * tx + r11 * ty + r12 * tz
    rtz = r20 * tx + r21 * ty + r22 * tz
    return x - rtx, y - rty, z - rtz


def preflight(path: Dict, calib: Dict) -> Optional[str]:
    if not path.get("strokes"):
        return "Nothing to draw - the path is empty."
    if path.get("out_of_bounds"):
        return "Path extends beyond the paper boundary."
    down = float(calib.get("pen_down_z_mm", 0))
    up = float(calib.get("pen_up_z_mm", 10))
    safe = float(calib.get("safe_z_mm", 50))
    if not (down < up <= safe):
        return "Invalid Z heights: require pen-down < pen-up <= safe."
    return None


class Executor:
    def __init__(self, client: DobotClient):
        self.client = client
        self.state = "idle"       # idle|preparing|running|paused|stopping|finished|failed
        self.message = ""
        self.completed = 0
        self.total = 0
        self._pause = False
        self._stop = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def status(self) -> Dict:
        with self._lock:
            return {
                "state": self.state,
                "message": self.message,
                "completed": self.completed,
                "total": self.total,
                "progress": (self.completed / self.total) if self.total else 0.0,
                "active": self.state in ("preparing", "running", "paused", "stopping"),
            }

    def _set(self, state=None, message=None):
        with self._lock:
            if state is not None:
                self.state = state
            if message is not None:
                self.message = message

    def start(self, path: Dict, dims: Dict, calib: Dict) -> Optional[str]:
        if self.status()["active"]:
            return "A run is already in progress."
        issue = preflight(path, calib)
        if issue:
            self._set("failed", issue)
            return issue
        self._pause = False
        self._stop = False
        self.completed = 0
        self.total = len(path["strokes"])
        self._set("preparing", "Preparing robot...")
        self._thread = threading.Thread(
            target=self._run, args=(path, dims, calib), daemon=True)
        self._thread.start()
        return None

    def pause(self):
        if self.state == "running":
            self._pause = True
            self._set(message="Pausing after current stroke...")

    def resume(self):
        if self.state == "paused":
            self._pause = False
            self._set("running", "Resuming...")

    def stop(self):
        if self.status()["active"]:
            self._stop = True
            self._pause = False
            self._set("stopping", "Stopping after current stroke...")

    def emergency_stop(self):
        self._stop = True
        try:
            self.client.emergency_stop()
        finally:
            self._set("failed", "Emergency stop issued.")

    # ---- worker ----------------------------------------------------------
    def _move(self, calib, x, y, z):
        # (x, y, z) is the desired pen-tip position; convert to flange target.
        fx, fy, fz = pentip_to_flange(calib, x, y, z)
        self.client.movl(fx, fy, fz,
                         float(calib.get("rx_deg", 180)),
                         float(calib.get("ry_deg", 0)),
                         float(calib.get("rz_deg", 0)),
                         user=int(calib.get("user_index", 0)),
                         tool=int(calib.get("tool_index", 0)))

    def _wait_if_paused(self):
        if self._pause and not self._stop:
            self._set("paused", "Paused.")
            while self._pause and not self._stop:
                time.sleep(0.1)
            if not self._stop:
                self._set("running", "Resuming...")

    def _run(self, path: Dict, dims: Dict, calib: Dict):
        try:
            self.client.clear_error()
            self.client.enable()
            self.client.set_speed_factor(int(dims.get("speed_percent", 50)))
            self._set("running", "Drawing...")

            pen_up_z = float(calib.get("pen_up_z_mm", 10))
            pen_down_z = float(calib.get("pen_down_z_mm", 0))
            safe_z = float(calib.get("safe_z_mm", 50))

            strokes: List[List[List[float]]] = path["strokes"]

            start = strokes[0][0]
            sx, sy = to_robot(calib, start[0], start[1])
            self._move(calib, sx, sy, safe_z)

            for i, poly in enumerate(strokes):
                if self._stop:
                    break
                self._wait_if_paused()
                if self._stop:
                    break

                fx, fy = to_robot(calib, poly[0][0], poly[0][1])
                self._move(calib, fx, fy, pen_up_z)
                self._move(calib, fx, fy, pen_down_z)
                for p in poly[1:]:
                    rx, ry = to_robot(calib, p[0], p[1])
                    self._move(calib, rx, ry, pen_down_z)
                self._move(calib, fx, fy, pen_up_z)
                self.client.sync()

                with self._lock:
                    self.completed = i + 1
                    self.message = f"Stroke {self.completed} of {self.total} done."

            last = strokes[-1][-1]
            lx, ly = to_robot(calib, last[0], last[1])
            self._move(calib, lx, ly, safe_z)
            self.client.sync()

            if self._stop:
                self._set("finished", "Stopped. Pen parked at safe height.")
            else:
                self._set("finished", "Drawing complete.")
        except RobotError as e:
            self._set("failed", str(e))
        except Exception as e:  # noqa: BLE001 - surface any failure to the UI
            self._set("failed", f"{type(e).__name__}: {e}")
