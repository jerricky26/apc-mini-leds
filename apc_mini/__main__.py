"""Launch the APC Mini LED controller."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import time
import webbrowser

from .animations import Animator, EFFECTS
from .controller import Controller
from .midi import list_apc_ports
from .server import EventHub, start_server


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.15)
        try:
            sock.connect((host, port))
            return True
        except OSError:
            return False


def _wait_port(host: str, port: int, timeout: float = 3.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _port_open(host, port):
            return True
        time.sleep(0.05)
    return False


def _hardware_selftest(ctl: Controller) -> int:
    from . import protocol as proto

    print("intro + inquiry…")
    info = ctl.connect()
    if not info.get("ok"):
        print("connect failed:", info, file=sys.stderr)
        return 1
    print("connected", info.get("hw"), info.get("device"))
    print("palette chase…")
    vels = [5, 9, 13, 21, 33, 45, 53, 3]
    for row in range(8):
        colors = [(0, 0, 0)] * 64
        for col, vel in enumerate(vels):
            colors[row * 8 + col] = proto.PALETTE_RGB[vel]
        ctl.apply_grid_rgb(colors, use_rgb=False)
        time.sleep(0.12)
    print("true RGB wash…")
    for hue_off in range(16):
        colors = []
        for i in range(64):
            colors.append(proto.hsv_to_rgb((i / 64) + hue_off / 16, 1, 1))
        ctl.apply_grid_rgb(colors, use_rgb=True)
        time.sleep(0.06)
    print("track + scene LEDs…")
    for i in range(8):
        ctl.set_track(i, 1)
        time.sleep(0.05)
    for i in range(8):
        ctl.set_scene(i, 1)
        time.sleep(0.05)
    time.sleep(0.4)
    print("identify chase…")
    ctl.identify()
    ctl.blackout()
    print("ok — pads, RGB SysEx, and side buttons responded without I/O errors")
    ctl.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Control LEDs on an AKAI APC mini mk2")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--web", action="store_true", help="open the UI in a browser")
    parser.add_argument("--headless", action="store_true", help="HTTP only, no window")
    parser.add_argument("--demo", action="store_true", help="run without MIDI hardware")
    parser.add_argument("--test", action="store_true", help="hardware LED self-test, then exit")
    parser.add_argument("--effect", choices=EFFECTS, help="start this effect")
    parser.add_argument("--hw", default=None, help="ALSA RawMIDI name, e.g. hw:mk2,0,0")
    args = parser.parse_args(argv)

    ctl = Controller()
    hub = EventHub()
    animator = Animator(ctl)

    def on_event(event: dict) -> None:
        hub.publish(event)
        if event.get("type") == "pad" and event.get("pressed"):
            animator.note_event(int(event["index"]), True)

    ctl.subscribe(on_event)

    if args.test:
        return _hardware_selftest(ctl)

    ports = list_apc_ports()
    demo = args.demo or not ports
    result = ctl.connect(args.hw, demo=demo)
    if not result.get("ok") and not demo:
        print("MIDI open failed, falling back to demo:", result, file=sys.stderr)
        ctl.connect(demo=True)

    if args.effect:
        ctl.set_effect(args.effect)

    animator.start()
    httpd = start_server(ctl, hub, animator, args.host, args.port)
    url = f"http://{args.host}:{args.port}/"
    _wait_port(args.host, args.port)
    print(f"APC Mini LEDs  {url}", flush=True)
    if ctl.connected:
        print("device:", ctl.device_label or ctl.hw, "(demo)" if ctl.demo else "", flush=True)
    else:
        print("device: not connected", flush=True)

    try:
        if args.headless:
            while True:
                time.sleep(1)
        elif args.web or os.environ.get("DISPLAY") in (None, ""):
            webbrowser.open(url)
            while True:
                time.sleep(1)
        else:
            from .desktop import gtk_available, open_window

            if gtk_available():
                return open_window(url)
            webbrowser.open(url)
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        animator.stop()
        try:
            httpd.shutdown()
        except Exception:
            pass
        ctl.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
