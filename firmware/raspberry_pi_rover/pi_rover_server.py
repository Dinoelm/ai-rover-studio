#!/usr/bin/env python3
"""Zero-dependency Wi-Fi Rover Server for Raspberry Pi (Zero 2W / Pi 3 / Pi 4 / Pi 5).

Run this script on your Raspberry Pi rover so AI-Rover Studio on your Ubuntu PC can
drive it over Wi-Fi using the built-in `wifi_http` driver!

Wiring (default BCM pins for L298N / TB6612FNG):
  Left Motor:  IN1=GPIO17, IN2=GPIO27, ENA=GPIO12
  Right Motor: IN3=GPIO22, IN4=GPIO23, ENB=GPIO13

Run on Raspberry Pi:
  python3 pi_rover_server.py --port 5000

Then set in AI-Rover Studio config.yaml:
  hardware:
    driver: "wifi_http"
    wifi_http:
      base_url: "http://<RASPBERRY_PI_IP>:5000"
"""

from __future__ import annotations

import argparse
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    from gpiozero import Motor  # type: ignore
except ImportError:
    Motor = None


class PiRoverController:
    def __init__(self, l_fwd: int, l_rev: int, l_ena: int | None, r_fwd: int, r_rev: int, r_ena: int | None) -> None:
        self.last_cmd_ts = time.monotonic()
        self.sim = Motor is None
        if self.sim:
            print("[WARN] gpiozero not found — running in console simulation mode.")
            self.left = None
            self.right = None
        else:
            lk = {"forward": l_fwd, "backward": l_rev}
            rk = {"forward": r_fwd, "backward": r_rev}
            if l_ena is not None:
                lk["enable"] = l_ena
            if r_ena is not None:
                rk["enable"] = r_ena
            self.left = Motor(**lk)
            self.right = Motor(**rk)

    def drive(self, left_pct: int, right_pct: int) -> None:
        self.last_cmd_ts = time.monotonic()
        left_pct = max(-100, min(100, int(left_pct)))
        right_pct = max(-100, min(100, int(right_pct)))
        if self.sim:
            print(f"[SIM] DRIVE L={left_pct:+d}% R={right_pct:+d}%")
            return
        self._apply(self.left, left_pct)
        self._apply(self.right, right_pct)

    def stop(self) -> None:
        self.drive(0, 0)

    @staticmethod
    def _apply(motor, pct: int) -> None:
        spd = abs(pct) / 100.0
        if pct > 0:
            motor.forward(spd)
        elif pct < 0:
            motor.backward(spd)
        else:
            motor.stop()


def make_handler(ctrl: PiRoverController):
    class Handler(BaseHTTPRequestHandler):
        def _ok(self, msg: str = "OK") -> None:
            body = msg.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/drive":
                left = int(qs.get("left", ["0"])[0])
                right = int(qs.get("right", ["0"])[0])
                ctrl.drive(left, right)
                self._ok(f"DRIVE {left} {right}")
            elif parsed.path == "/stop":
                ctrl.stop()
                self._ok("STOP")
            elif parsed.path == "/led":
                color = qs.get("color", ["blue"])[0]
                self._ok(f"LED {color}")
            else:
                self._ok("AI-Rover Raspberry Pi Server Ready")

        def log_message(self, format: str, *args) -> None:
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Rover Wi-Fi Server for Raspberry Pi")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--watchdog", type=float, default=2.0, help="Auto-stop if no command for N seconds")
    args = parser.parse_args()

    ctrl = PiRoverController(17, 27, 12, 22, 23, 13)
    stop_ev = threading.Event()

    def _watchdog() -> None:
        while not stop_ev.is_set():
            if args.watchdog > 0 and (time.monotonic() - ctrl.last_cmd_ts) > args.watchdog:
                ctrl.stop()
            stop_ev.wait(0.3)

    threading.Thread(target=_watchdog, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(ctrl))
    print(f"Raspberry Pi AI-Rover server listening on http://0.0.0.0:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_ev.set()
        ctrl.stop()
        server.server_close()


if __name__ == "__main__":
    main()
