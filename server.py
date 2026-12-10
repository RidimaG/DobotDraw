"""DobotDraw web server - standard library only (no pip installs needed).

Run on the PC:   python web/server.py
Then on the iPad, open:  http://<PC-LAN-IP>:8000  in Safari.

The PC hosts the UI + planner + Nova 5 TCP client. The iPad is just the
drawing surface (Apple Pencil works via the browser canvas).

SECURITY NOTE: this binds to the local network with NO authentication and can
command a robot. Only run it on a trusted LAN. Anyone who can reach
http://<PC-IP>:8000 can drive the arm.
"""

from __future__ import annotations

import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engine import planner
from engine.executor import Executor, preflight
from engine.robot import DobotClient, RobotError, describe_mode

HOST = "0.0.0.0"
PORT = 8000
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

# ---------------------------------------------------------------------------
# Shared application state (single user / single robot).
# ---------------------------------------------------------------------------
ROBOT = DobotClient()
EXECUTOR = Executor(ROBOT)
STATE = {
    "planned": {"strokes": []},
    "dims": {},
    "calib": {},
    "conn_status": "disconnected",
    "robot_mode": -99,
}

DEFAULT_DIMS = {
    "width_mm": 50.0, "height_mm": 50.0,
    "offset_left_mm": 20.0, "offset_bottom_mm": 20.0,
    "paper_width_mm": 210.0, "paper_height_mm": 297.0,
    "maintain_aspect": True, "fit_to_paper": False,
    "rotation_deg": 0.0, "mirror_x": False, "mirror_y": False,
    "speed_percent": 50,
}
DEFAULT_CALIB = {
    "origin_x_mm": 300.0, "origin_y_mm": 0.0, "theta_deg": 0.0,
    "flip_x": False, "flip_y": False,
    "pen_down_z_mm": 0.0, "pen_up_z_mm": 10.0, "safe_z_mm": 50.0,
    "rx_deg": 178.91, "ry_deg": -0.41, "rz_deg": -4.79,
    "tcp_x_mm": -46.45, "tcp_y_mm": -0.93, "tcp_z_mm": 113.36,
    "user_index": 0, "tool_index": 0,
}


def lan_ip() -> str:
    """Best-effort primary LAN IP for printing a convenient URL."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Handler(BaseHTTPRequestHandler):
    # Quieter logging.
    def log_message(self, fmt, *args):
        pass

    # ---- helpers ----
    def _send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    # ---- routing ----
    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route == "/" or route == "/index.html":
            self._send_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
        elif route == "/app.js":
            self._send_file(os.path.join(STATIC_DIR, "app.js"), "application/javascript")
        elif route == "/style.css":
            self._send_file(os.path.join(STATIC_DIR, "style.css"), "text/css")
        elif route == "/api/status":
            self._api_status()
        else:
            self.send_error(404)

    def do_POST(self):
        route = self.path.split("?", 1)[0]
        try:
            handlers = {
                "/api/plan": self._api_plan,
                "/api/connect": self._api_connect,
                "/api/disconnect": self._api_disconnect,
                "/api/execute": self._api_execute,
                "/api/pause": self._api_pause,
                "/api/resume": self._api_resume,
                "/api/stop": self._api_stop,
                "/api/estop": self._api_estop,
            }
            fn = handlers.get(route)
            if fn is None:
                self.send_error(404)
                return
            fn()
        except Exception as e:  # noqa: BLE001
            self._send_json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 400)

    # ---- API endpoints ----
    def _api_plan(self):
        data = self._read_json()
        dims = {**DEFAULT_DIMS, **(data.get("dims") or {})}
        strokes = data.get("strokes") or []
        path = planner.plan(strokes, dims)
        STATE["planned"] = path
        STATE["dims"] = dims
        self._send_json({"ok": True, "path": path})

    def _api_connect(self):
        data = self._read_json()
        STATE["calib"] = {**DEFAULT_CALIB, **(data.get("calib") or {})}
        ip = data.get("ip", "192.168.1.6")
        simulate = bool(data.get("simulate"))
        try:
            mode = ROBOT.connect(
                ip,
                int(data.get("dashboard_port", 29999)),
                int(data.get("move_port", 30003)),
                simulate=simulate,
            )
            STATE["robot_mode"] = mode
            STATE["conn_status"] = "connected"
            self._send_json({"ok": True, "mode": mode, "mode_text": describe_mode(mode)})
        except (RobotError, OSError) as e:
            STATE["conn_status"] = "failed"
            self._send_json({"ok": False, "error": str(e)}, 200)

    def _api_disconnect(self):
        ROBOT.disconnect()
        STATE["conn_status"] = "disconnected"
        self._send_json({"ok": True})

    def _api_execute(self):
        data = self._read_json()
        if data.get("dims"):
            STATE["dims"] = {**DEFAULT_DIMS, **data["dims"]}
        if data.get("calib"):
            STATE["calib"] = {**DEFAULT_CALIB, **data["calib"]}
        calib = {**DEFAULT_CALIB, **STATE.get("calib", {})}
        if not ROBOT.connected:
            self._send_json({"ok": False, "error": "Not connected to the robot."}, 200)
            return
        issue = EXECUTOR.start(STATE["planned"], STATE.get("dims", DEFAULT_DIMS), calib)
        self._send_json({"ok": issue is None, "error": issue})

    def _api_pause(self):
        EXECUTOR.pause()
        self._send_json({"ok": True})

    def _api_resume(self):
        EXECUTOR.resume()
        self._send_json({"ok": True})

    def _api_stop(self):
        EXECUTOR.stop()
        self._send_json({"ok": True})

    def _api_estop(self):
        EXECUTOR.emergency_stop()
        self._send_json({"ok": True})

    def _api_status(self):
        calib = {**DEFAULT_CALIB, **STATE.get("calib", {})}
        self._send_json({
            "ok": True,
            "connected": ROBOT.connected,
            "simulate": ROBOT.simulate,
            "conn_status": STATE["conn_status"],
            "robot_mode": STATE["robot_mode"],
            "robot_mode_text": describe_mode(STATE["robot_mode"]),
            "execution": EXECUTOR.status(),
            "preflight": preflight(STATE.get("planned", {"strokes": []}), calib),
        })


def main():
    ip = lan_ip()
    print("=" * 60)
    print("  DobotDraw server running (standard library only)")
    print("=" * 60)
    print(f"  On this PC:        http://localhost:{PORT}")
    print(f"  On your iPad:      http://{ip}:{PORT}")
    print()
    print("  Open that iPad URL in Safari (same Wi-Fi).")
    print("  If the iPad can't reach it, allow Python through the")
    print("  Windows firewall when prompted (Private networks).")
    print("  Press Ctrl+C to stop.")
    print("=" * 60)
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        httpd.shutdown()


if __name__ == "__main__":
    main()
