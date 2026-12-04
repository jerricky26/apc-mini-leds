"""Local HTTP API + static UI for APC Mini LED control."""

from __future__ import annotations

import json
import queue
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .controller import Controller
from .animations import EFFECTS, Animator

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
PRESET_PATH = Path.home() / ".config" / "apc-mini-leds" / "presets.json"


class EventHub:
    def __init__(self) -> None:
        self._clients: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._last_grid = 0.0

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=64)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def publish(self, event: dict[str, Any]) -> None:
        et = event.get("type")
        if et == "grid":
            now = time.monotonic()
            if now - self._last_grid < 0.07:
                return
            self._last_grid = now
        payload = json.dumps(event, separators=(",", ":"))
        with self._lock:
            clients = list(self._clients)
        dead = []
        for q in clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            self.unsubscribe(q)


def load_presets() -> dict[str, Any]:
    if not PRESET_PATH.is_file():
        return {}
    try:
        return json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_presets(data: dict[str, Any]) -> None:
    PRESET_PATH.parent.mkdir(parents=True, exist_ok=True)
    PRESET_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def make_handler(ctl: Controller, hub: EventHub, animator: Animator):
    class Handler(SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB), **kwargs)

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _json(self, obj: Any, code: int = 200) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            raw = self.rfile.read(min(n, 1_000_000))
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/api/state":
                self._json(ctl.snapshot())
                return
            if path == "/api/effects":
                self._json({"effects": list(EFFECTS)})
                return
            if path == "/api/presets":
                self._json({"presets": load_presets()})
                return
            if path == "/api/events":
                self._sse()
                return
            if path == "/":
                self.path = "/index.html"
            return SimpleHTTPRequestHandler.do_GET(self)

        def _sse(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            q = hub.subscribe()
            try:
                hello = json.dumps({"type": "hello", "state": ctl.snapshot()}, separators=(",", ":"))
                self.wfile.write(f"data: {hello}\n\n".encode())
                self.wfile.flush()
                while True:
                    try:
                        payload = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue
                    self.wfile.write(f"data: {payload}\n\n".encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return
            finally:
                hub.unsubscribe(q)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._json({"ok": False, "error": "bad json"}, 400)
                return
            try:
                result = self._dispatch(path, body)
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": str(exc)}, 400)
                return
            self._json(result if result is not None else {"ok": True})

        def _dispatch(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
            if path == "/api/connect":
                return ctl.connect(body.get("hw"), demo=bool(body.get("demo")))
            if path == "/api/color":
                if "vel" in body:
                    ctl.set_color_vel(int(body["vel"]))
                elif "hex" in body:
                    ctl.set_color_hex(str(body["hex"]), snap=body.get("snap"))
                elif "rgb" in body:
                    r, g, b = body["rgb"]
                    ctl.set_color_rgb(int(r), int(g), int(b), snap=body.get("snap"))
                if "snap" in body and "hex" not in body and "rgb" not in body:
                    ctl.snap_palette = bool(body["snap"])
                return {"ok": True, "color": ctl.snapshot()["color"]}
            if path == "/api/behavior":
                ctl.set_channel(int(body.get("channel", 6)))
                return {"ok": True, "channel": ctl.channel}
            if path == "/api/paint":
                notes = body.get("notes")
                if notes is None and "index" in body:
                    notes = [int(body["index"])]
                ctl.paint_many([int(n) for n in (notes or [])])
                return {"ok": True}
            if path == "/api/pad-off":
                ctl.set_pad_off(int(body["index"]))
                return {"ok": True}
            if path == "/api/fill":
                ctl.fill()
                return {"ok": True}
            if path == "/api/clear":
                ctl.blackout()
                ctl.set_effect("paint")
                return {"ok": True}
            if path == "/api/random":
                ctl.randomize()
                ctl.set_effect("paint")
                return {"ok": True}
            if path == "/api/identify":
                threading.Thread(target=ctl.identify, daemon=True).start()
                return {"ok": True}
            if path == "/api/track":
                ctl.set_track(int(body["index"]), int(body.get("state", 1)))
                return {"ok": True, "tracks": ctl.tracks}
            if path == "/api/scene":
                ctl.set_scene(int(body["index"]), int(body.get("state", 1)))
                return {"ok": True, "scenes": ctl.scenes}
            if path == "/api/tool":
                ctl.set_paint_mode(str(body.get("mode", "paint")))
                return {"ok": True, "paint_mode": ctl.paint_mode}
            if path == "/api/effect":
                name = str(body.get("name", "paint"))
                if name not in EFFECTS:
                    return {"ok": False, "error": f"unknown effect {name}"}
                if "speed" in body:
                    ctl.set_speed(float(body["speed"]))
                if "intensity" in body:
                    ctl.set_intensity(float(body["intensity"]))
                ctl.set_effect(name)
                return {"ok": True, "effect": ctl.effect}
            if path == "/api/speed":
                ctl.set_speed(float(body.get("speed", 1)))
                return {"ok": True, "speed": ctl.effect_speed}
            if path == "/api/intensity":
                ctl.set_intensity(float(body.get("intensity", 1)))
                return {"ok": True, "intensity": ctl.effect_intensity}
            if path == "/api/flags":
                if "listen_hw" in body:
                    ctl.listen_hw = bool(body["listen_hw"])
                if "map_faders" in body:
                    ctl.map_faders = bool(body["map_faders"])
                if "snap" in body:
                    ctl.snap_palette = bool(body["snap"])
                return {"ok": True}
            if path == "/api/preset":
                action = body.get("action")
                name = str(body.get("name") or "slot1")
                presets = load_presets()
                if action == "save":
                    snap = ctl.snapshot()
                    presets[name] = {
                        "pads": snap["pads"],
                        "tracks": snap["tracks"],
                        "scenes": snap["scenes"],
                    }
                    save_presets(presets)
                    return {"ok": True, "presets": list(presets)}
                if action == "load":
                    if name not in presets:
                        return {"ok": False, "error": "missing preset"}
                    ctl.set_effect("paint")
                    ctl.load_preset(presets[name])
                    return {"ok": True}
                if action == "delete":
                    presets.pop(name, None)
                    save_presets(presets)
                    return {"ok": True, "presets": list(presets)}
                return {"ok": True, "presets": list(presets)}
            return {"ok": False, "error": "not found"}

    return Handler


def start_server(ctl: Controller, hub: EventHub, animator: Animator, host: str, port: int) -> ThreadingHTTPServer:
    handler = make_handler(ctl, hub, animator)
    httpd = ThreadingHTTPServer((host, port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True, name="apc-http")
    thread.start()
    return httpd
