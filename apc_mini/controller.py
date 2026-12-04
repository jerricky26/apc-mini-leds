"""High-level APC mini mk2 LED state and hardware I/O."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from . import protocol as proto
from .midi import AlsaRawMidi, DummyMidi, MidiReader, list_apc_ports


Listener = Callable[[dict[str, Any]], None]


class Controller:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.port: AlsaRawMidi | DummyMidi | None = None
        self.reader: MidiReader | None = None
        self.connected = False
        self.demo = False
        self.hw = ""
        self.device_label = ""
        self.error = ""
        self.pads: list[dict[str, Any]] = [self._empty_pad(i) for i in range(proto.PAD_COUNT)]
        self.tracks = [0] * 8
        self.scenes = [0] * 8
        self.faders = [0] * 9
        self.shift = False
        self.channel = proto.SOLID_FULL
        self.color_vel = 5
        self.color_rgb = proto.PALETTE_RGB[5]
        self.color_hex = proto.PALETTE_HEX[5]
        self.snap_palette = True
        self.paint_mode = "paint"  # paint | erase | toggle | pick
        self.effect = "paint"
        self.effect_speed = 1.0
        self.effect_intensity = 1.0
        self.map_faders = False
        self.listen_hw = True
        self._listeners: list[Listener] = []
        self._pressed: set[int] = set()

    @staticmethod
    def _empty_pad(i: int) -> dict[str, Any]:
        row, col = proto.note_to_row_col(i)
        return {
            "i": i,
            "row": row,
            "col": col,
            "on": False,
            "vel": 0,
            "ch": proto.SOLID_FULL,
            "rgb": [0, 0, 0],
            "hex": "#000000",
            "rgb_mode": False,
        }

    def subscribe(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def emit(self, event: dict[str, Any]) -> None:
        for fn in list(self._listeners):
            try:
                fn(event)
            except Exception:
                pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self.connected,
                "demo": self.demo,
                "hw": self.hw,
                "device": self.device_label,
                "error": self.error,
                "pads": list(self.pads),
                "tracks": list(self.tracks),
                "scenes": list(self.scenes),
                "faders": list(self.faders),
                "shift": self.shift,
                "channel": self.channel,
                "behavior": list(proto.BEHAVIORS[self.channel]),
                "color": {
                    "vel": self.color_vel,
                    "rgb": list(self.color_rgb),
                    "hex": self.color_hex,
                    "snap": self.snap_palette,
                },
                "paint_mode": self.paint_mode,
                "effect": self.effect,
                "speed": self.effect_speed,
                "intensity": self.effect_intensity,
                "map_faders": self.map_faders,
                "listen_hw": self.listen_hw,
                "palette": list(proto.PALETTE_HEX),
                "named": [{"name": n, "vel": v, "hex": proto.PALETTE_HEX[v]} for n, v in proto.NAMED_COLORS],
                "behaviors": [
                    {"ch": ch, "kind": kind, "rate": rate} for ch, kind, rate in proto.BEHAVIORS
                ],
                "track_labels": list(proto.TRACK_LABELS),
                "scene_labels": list(proto.SCENE_LABELS),
            }

    def connect(self, hw: str | None = None, demo: bool = False) -> dict[str, Any]:
        self.close()
        if demo:
            self.port = DummyMidi()
            self.demo = True
            self.connected = True
            self.hw = "dummy"
            self.device_label = self.port.name
            self.error = ""
            self.emit({"type": "connected", "demo": True, "hw": self.hw})
            return {"ok": True, "demo": True, "hw": self.hw}

        ports = list_apc_ports()
        if hw is None:
            hw = ports[0][0] if ports else "hw:mk2,0,0"
        try:
            self.port = AlsaRawMidi(hw)
        except OSError as exc:
            self.error = str(exc)
            self.connected = False
            self.emit({"type": "error", "error": self.error})
            return {"ok": False, "error": self.error, "ports": ports}

        self.hw = hw
        self.device_label = next((d for p, d in ports if p == hw), hw)
        self.demo = False
        self.connected = True
        self.error = ""
        self._send(proto.intro_sysex())
        self._send(proto.device_inquiry())
        self.reader = MidiReader(self.port, self._on_midi, self._on_midi_error)
        self.reader.start()
        time.sleep(0.05)
        self.blackout()
        self.emit({"type": "connected", "demo": False, "hw": self.hw, "device": self.device_label})
        return {"ok": True, "hw": self.hw, "device": self.device_label, "ports": ports}

    def close(self) -> None:
        if self.reader is not None:
            self.reader.stop()
            self.reader = None
        if self.port is not None:
            try:
                self.port.close()
            except Exception:
                pass
            self.port = None
        self.connected = False

    def _on_midi_error(self, message: str) -> None:
        self.error = message
        self.connected = False
        self.emit({"type": "error", "error": message})

    def _send(self, data: bytes) -> None:
        if not data or self.port is None:
            return
        try:
            self.port.write(data)
        except OSError as exc:
            self.error = str(exc)
            self.connected = False
            self.emit({"type": "error", "error": str(exc)})

    def _on_midi(self, event: tuple) -> None:
        kind = event[0]
        if kind == "sysex":
            faders = proto.parse_intro_reply(event[1])
            if faders:
                with self._lock:
                    for i, val in enumerate(faders[:9]):
                        self.faders[i] = val
                self.emit({"type": "faders", "faders": list(self.faders)})
            return
        if kind == "cc":
            _ch, cc, val = event[1], event[2], event[3]
            if cc in proto.FADER_CCS:
                idx = cc - proto.FADER_CCS[0]
                with self._lock:
                    self.faders[idx] = val
                    if self.map_faders:
                        self._apply_fader_map(idx, val)
                self.emit({"type": "fader", "index": idx, "value": val, "faders": list(self.faders)})
            return
        if kind in ("note_on", "note_off"):
            _ch, note, vel = event[1], event[2], event[3]
            pressed = kind == "note_on" and vel > 0
            self._handle_button(note, pressed, vel)

    def _apply_fader_map(self, idx: int, val: int) -> None:
        t = val / 127.0
        if idx == 0:
            r, g, b = self.color_rgb
            self.set_color_rgb(int(t * 255), g, b, snap=False)
        elif idx == 1:
            r, g, b = self.color_rgb
            self.set_color_rgb(r, int(t * 255), b, snap=False)
        elif idx == 2:
            r, g, b = self.color_rgb
            self.set_color_rgb(r, g, int(t * 255), snap=False)
        elif idx == 3:
            self.effect_speed = 0.15 + t * 2.8
        elif idx == 4:
            self.effect_intensity = t
        elif idx == 8:
            # master -> solid brightness channels 0-6
            self.channel = min(6, int(t * 6 + 0.5))

    def _handle_button(self, note: int, pressed: bool, vel: int) -> None:
        if note == proto.SHIFT_NOTE:
            with self._lock:
                self.shift = pressed
            self.emit({"type": "shift", "pressed": pressed})
            return
        if note in proto.TRACK_NOTES:
            idx = note - proto.TRACK_NOTES[0]
            if pressed:
                self._hw_track(idx)
            self.emit({"type": "track", "index": idx, "pressed": pressed})
            return
        if note in proto.SCENE_NOTES:
            idx = note - proto.SCENE_NOTES[0]
            if pressed:
                self._hw_scene(idx)
            self.emit({"type": "scene", "index": idx, "pressed": pressed})
            return
        if 0 <= note < proto.PAD_COUNT:
            if pressed:
                self._pressed.add(note)
            else:
                self._pressed.discard(note)
            if pressed and self.listen_hw:
                self._hw_pad(note)
            self.emit({"type": "pad", "index": note, "pressed": pressed, "velocity": vel})

    def _hw_pad(self, note: int) -> None:
        if self.shift or self.paint_mode == "pick":
            self.pick_pad(note)
            return
        if self.effect == "life":
            with self._lock:
                pad = self.pads[note]
            if pad["on"]:
                self.set_pad_off(note)
            else:
                self.paint_pad(note)
            return
        if self.paint_mode == "erase":
            self.set_pad_off(note)
        elif self.paint_mode == "toggle":
            with self._lock:
                on = self.pads[note]["on"]
            if on:
                self.set_pad_off(note)
            else:
                self.paint_pad(note)
        else:
            self.paint_pad(note)

    def _hw_track(self, idx: int) -> None:
        # Tools on the red row.
        modes = ("paint", "erase", "toggle", "pick")
        if idx < 4:
            self.paint_mode = modes[idx]
            self._sync_track_leds()
            self.emit({"type": "tool", "paint_mode": self.paint_mode})
        elif idx == 4:
            self.fill()
        elif idx == 5:
            self.randomize()
        elif idx == 6:
            self.blackout()
        elif idx == 7:
            self.identify()

    def _hw_scene(self, idx: int) -> None:
        names = ("paint", "rainbow", "plasma", "fire", "rain", "sparkle", "scanner", "life")
        self.set_effect(names[idx])

    def _sync_track_leds(self) -> None:
        modes = ("paint", "erase", "toggle", "pick")
        for i in range(8):
            on = i < 4 and self.paint_mode == modes[i]
            self.set_track(i, 1 if on else 0, emit=False)
        self.emit({"type": "tracks", "tracks": list(self.tracks)})

    def _sync_scene_leds(self) -> None:
        names = ("paint", "rainbow", "plasma", "fire", "rain", "sparkle", "scanner", "life")
        for i, name in enumerate(names):
            self.set_scene(i, 1 if self.effect == name else 0, emit=False)
        self.emit({"type": "scenes", "scenes": list(self.scenes)})

    def set_color_vel(self, vel: int) -> None:
        vel = proto.clamp7(vel)
        with self._lock:
            self.color_vel = vel
            self.color_rgb = proto.PALETTE_RGB[vel]
            self.color_hex = proto.PALETTE_HEX[vel]
            self.snap_palette = True
        self.emit({"type": "color", "color": self.snapshot()["color"]})

    def set_color_rgb(self, r: int, g: int, b: int, snap: bool | None = None) -> None:
        r, g, b = proto.clamp8(r), proto.clamp8(g), proto.clamp8(b)
        vel = proto.nearest_palette(r, g, b)
        if snap is None:
            snap = self.snap_palette
        with self._lock:
            self.color_rgb = (r, g, b)
            self.color_hex = proto.rgb_to_hex(r, g, b)
            self.color_vel = vel
            self.snap_palette = bool(snap)
        self.emit({"type": "color", "color": self.snapshot()["color"]})

    def set_color_hex(self, hex_color: str, snap: bool | None = None) -> None:
        r, g, b = proto.hex_to_rgb(hex_color)
        self.set_color_rgb(r, g, b, snap=snap)

    def set_channel(self, channel: int) -> None:
        self.channel = max(0, min(15, int(channel)))
        self.emit({"type": "behavior", "channel": self.channel, "behavior": list(proto.BEHAVIORS[self.channel])})

    def set_paint_mode(self, mode: str) -> None:
        if mode not in ("paint", "erase", "toggle", "pick"):
            raise ValueError(mode)
        self.paint_mode = mode
        self._sync_track_leds()
        self.emit({"type": "tool", "paint_mode": mode})

    def set_effect(self, name: str) -> None:
        self.effect = name
        self._sync_scene_leds()
        self.emit({"type": "effect", "effect": name, "speed": self.effect_speed})

    def set_speed(self, speed: float) -> None:
        self.effect_speed = max(0.05, min(4.0, float(speed)))
        self.emit({"type": "speed", "speed": self.effect_speed})

    def set_intensity(self, value: float) -> None:
        self.effect_intensity = max(0.0, min(1.0, float(value)))

    def pick_pad(self, note: int) -> None:
        with self._lock:
            pad = self.pads[note]
            rgb = tuple(pad["rgb"])
            vel = pad["vel"]
            snap = not pad["rgb_mode"]
        if pad["on"] and pad["rgb_mode"]:
            self.set_color_rgb(rgb[0], rgb[1], rgb[2], snap=False)
        else:
            self.set_color_vel(vel if pad["on"] else 0)
            if snap:
                self.snap_palette = True

    def paint_pad(self, note: int, *, vel: int | None = None, rgb: tuple[int, int, int] | None = None, channel: int | None = None) -> None:
        note = int(note) & 63
        ch = self.channel if channel is None else channel
        if rgb is not None:
            r, g, b = rgb
            use_rgb = True
            vel_use = proto.nearest_palette(r, g, b)
        elif not self.snap_palette:
            r, g, b = self.color_rgb
            use_rgb = True
            vel_use = self.color_vel
        else:
            vel_use = self.color_vel if vel is None else proto.clamp7(vel)
            r, g, b = proto.PALETTE_RGB[vel_use]
            use_rgb = False
        with self._lock:
            self.pads[note] = {
                "i": note,
                "row": note // 8,
                "col": note % 8,
                "on": vel_use > 0 or (use_rgb and (r | g | b) > 0),
                "vel": vel_use,
                "ch": ch,
                "rgb": [r, g, b],
                "hex": proto.rgb_to_hex(r, g, b),
                "rgb_mode": use_rgb,
            }
            pad = dict(self.pads[note])
        if use_rgb:
            self._send(proto.rgb_sysex_one(note, r, g, b))
        else:
            self._send(proto.pad_palette_msg(note, vel_use, ch))
        self.emit({"type": "pad_state", "pad": pad})

    def set_pad_off(self, note: int) -> None:
        note = int(note) & 63
        with self._lock:
            self.pads[note] = self._empty_pad(note)
            pad = dict(self.pads[note])
        self._send(proto.pad_palette_msg(note, 0, proto.SOLID_FULL))
        self.emit({"type": "pad_state", "pad": pad})

    def paint_many(self, notes: list[int]) -> None:
        for n in notes:
            if self.paint_mode == "erase":
                self.set_pad_off(n)
            elif self.paint_mode == "toggle":
                with self._lock:
                    on = self.pads[n]["on"]
                if on:
                    self.set_pad_off(n)
                else:
                    self.paint_pad(n)
            elif self.paint_mode == "pick":
                if notes:
                    self.pick_pad(notes[0])
                    return
            else:
                self.paint_pad(n)

    def fill(self) -> None:
        if self.snap_palette:
            buf = bytearray()
            vel = self.color_vel
            ch = self.channel
            rgb = list(proto.PALETTE_RGB[vel])
            hex_color = proto.PALETTE_HEX[vel]
            with self._lock:
                for i in range(proto.PAD_COUNT):
                    self.pads[i] = {
                        "i": i,
                        "row": i // 8,
                        "col": i % 8,
                        "on": vel > 0,
                        "vel": vel,
                        "ch": ch,
                        "rgb": rgb,
                        "hex": hex_color,
                        "rgb_mode": False,
                    }
                    buf += proto.pad_palette_msg(i, vel, ch)
            self._send(bytes(buf))
        else:
            r, g, b = self.color_rgb
            with self._lock:
                for i in range(proto.PAD_COUNT):
                    self.pads[i] = {
                        "i": i,
                        "row": i // 8,
                        "col": i % 8,
                        "on": True,
                        "vel": self.color_vel,
                        "ch": self.channel,
                        "rgb": [r, g, b],
                        "hex": self.color_hex,
                        "rgb_mode": True,
                    }
            self._send(proto.rgb_sysex_range(0, 63, r, g, b))
        self.emit({"type": "grid", "pads": list(self.pads)})

    def blackout(self) -> None:
        buf = bytearray()
        with self._lock:
            for i in range(proto.PAD_COUNT):
                self.pads[i] = self._empty_pad(i)
                buf += proto.pad_palette_msg(i, 0, proto.SOLID_FULL)
            for i, note in enumerate(proto.TRACK_NOTES):
                self.tracks[i] = 0
                buf += proto.button_msg(note, 0)
            for i, note in enumerate(proto.SCENE_NOTES):
                self.scenes[i] = 0
                buf += proto.button_msg(note, 0)
        self._send(bytes(buf))
        self._sync_track_leds()
        self._sync_scene_leds()
        self.emit({"type": "grid", "pads": list(self.pads), "tracks": list(self.tracks), "scenes": list(self.scenes)})

    def randomize(self) -> None:
        import random

        buf = bytearray()
        with self._lock:
            for i in range(proto.PAD_COUNT):
                vel = random.choice([0, 0, 0, 3, 5, 9, 13, 21, 33, 45, 53, 57, 96])
                rgb = list(proto.PALETTE_RGB[vel])
                self.pads[i] = {
                    "i": i,
                    "row": i // 8,
                    "col": i % 8,
                    "on": vel > 0,
                    "vel": vel,
                    "ch": self.channel,
                    "rgb": rgb,
                    "hex": proto.PALETTE_HEX[vel],
                    "rgb_mode": False,
                }
                buf += proto.pad_palette_msg(i, vel, self.channel)
        self._send(bytes(buf))
        self.emit({"type": "grid", "pads": list(self.pads)})

    def set_track(self, index: int, state: int, emit: bool = True) -> None:
        index = max(0, min(7, int(index)))
        state = max(0, min(2, int(state)))
        with self._lock:
            self.tracks[index] = state
        self._send(proto.button_msg(proto.TRACK_NOTES[index], state))
        if emit:
            self.emit({"type": "tracks", "tracks": list(self.tracks)})

    def set_scene(self, index: int, state: int, emit: bool = True) -> None:
        index = max(0, min(7, int(index)))
        state = max(0, min(2, int(state)))
        with self._lock:
            self.scenes[index] = state
        self._send(proto.button_msg(proto.SCENE_NOTES[index], state))
        if emit:
            self.emit({"type": "scenes", "scenes": list(self.scenes)})

    def apply_grid_rgb(self, colors: list[tuple[int, int, int]], *, use_rgb: bool = False, channel: int | None = None) -> None:
        ch = self.channel if channel is None else channel
        if len(colors) != proto.PAD_COUNT:
            raise ValueError("expected 64 colors")
        if use_rgb:
            with self._lock:
                for i, (r, g, b) in enumerate(colors):
                    vel = proto.nearest_palette(r, g, b)
                    on = (r | g | b) > 0
                    self.pads[i] = {
                        "i": i,
                        "row": i // 8,
                        "col": i % 8,
                        "on": on,
                        "vel": vel if on else 0,
                        "ch": ch,
                        "rgb": [r, g, b],
                        "hex": proto.rgb_to_hex(r, g, b),
                        "rgb_mode": True,
                    }
            for msg in proto.rgb_sysex_grid_chunks(colors):
                self._send(msg)
        else:
            buf = bytearray()
            with self._lock:
                for i, (r, g, b) in enumerate(colors):
                    vel = proto.nearest_palette(r, g, b) if (r | g | b) else 0
                    rgb = list(proto.PALETTE_RGB[vel])
                    self.pads[i] = {
                        "i": i,
                        "row": i // 8,
                        "col": i % 8,
                        "on": vel > 0,
                        "vel": vel,
                        "ch": ch,
                        "rgb": rgb,
                        "hex": proto.PALETTE_HEX[vel],
                        "rgb_mode": False,
                    }
                    buf += proto.pad_palette_msg(i, vel, ch)
            self._send(bytes(buf))
        self.emit({"type": "grid", "pads": list(self.pads)})

    def apply_grid_vel(self, vels: list[int], channel: int | None = None) -> None:
        ch = self.channel if channel is None else channel
        buf = bytearray()
        with self._lock:
            for i, vel in enumerate(vels):
                vel = proto.clamp7(vel)
                rgb = list(proto.PALETTE_RGB[vel])
                self.pads[i] = {
                    "i": i,
                    "row": i // 8,
                    "col": i % 8,
                    "on": vel > 0,
                    "vel": vel,
                    "ch": ch,
                    "rgb": rgb,
                    "hex": proto.PALETTE_HEX[vel],
                    "rgb_mode": False,
                }
                buf += proto.pad_palette_msg(i, vel, ch)
        self._send(bytes(buf))
        self.emit({"type": "grid", "pads": list(self.pads)})

    def identify(self) -> None:
        """Quick hardware chase so you can see the mapping."""
        saved = [dict(p) for p in self.pads]
        for i in range(proto.PAD_COUNT):
            self._send(proto.pad_palette_msg(i, 21, proto.SOLID_FULL))
            time.sleep(0.018)
            self._send(proto.pad_palette_msg(i, 0, proto.SOLID_FULL))
        for i, note in enumerate(proto.TRACK_NOTES):
            self._send(proto.button_msg(note, 1))
            time.sleep(0.04)
            self._send(proto.button_msg(note, 0))
        for i, note in enumerate(proto.SCENE_NOTES):
            self._send(proto.button_msg(note, 1))
            time.sleep(0.04)
            self._send(proto.button_msg(note, 0))
        # restore
        buf = bytearray()
        with self._lock:
            self.pads = saved
            for p in self.pads:
                if p["rgb_mode"] and p["on"]:
                    self._send(proto.rgb_sysex_one(p["i"], *p["rgb"]))
                else:
                    buf += proto.pad_palette_msg(p["i"], p["vel"], p["ch"])
        if buf:
            self._send(bytes(buf))
        self._sync_track_leds()
        self._sync_scene_leds()
        self.emit({"type": "grid", "pads": list(self.pads)})

    def load_preset(self, data: dict[str, Any]) -> None:
        pads = data.get("pads") or []
        buf = bytearray()
        rgb_items: list[tuple[int, int, int, int, int]] = []
        with self._lock:
            for i in range(proto.PAD_COUNT):
                src = pads[i] if i < len(pads) else {}
                vel = int(src.get("vel", 0))
                ch = int(src.get("ch", proto.SOLID_FULL))
                rgb = src.get("rgb") or list(proto.PALETTE_RGB[vel if 0 <= vel < 128 else 0])
                rgb_mode = bool(src.get("rgb_mode"))
                on = bool(src.get("on", vel > 0))
                if not on:
                    vel, rgb, rgb_mode = 0, [0, 0, 0], False
                self.pads[i] = {
                    "i": i,
                    "row": i // 8,
                    "col": i % 8,
                    "on": on,
                    "vel": vel,
                    "ch": ch,
                    "rgb": list(rgb),
                    "hex": proto.rgb_to_hex(*rgb[:3]),
                    "rgb_mode": rgb_mode,
                }
                if rgb_mode and on:
                    rgb_items.append((i, i, int(rgb[0]), int(rgb[1]), int(rgb[2])))
                else:
                    buf += proto.pad_palette_msg(i, vel if on else 0, ch)
            tracks = data.get("tracks") or [0] * 8
            scenes = data.get("scenes") or [0] * 8
            for i in range(8):
                self.tracks[i] = int(tracks[i]) if i < len(tracks) else 0
                buf += proto.button_msg(proto.TRACK_NOTES[i], self.tracks[i])
                self.scenes[i] = int(scenes[i]) if i < len(scenes) else 0
                buf += proto.button_msg(proto.SCENE_NOTES[i], self.scenes[i])
        if buf:
            self._send(bytes(buf))
        if rgb_items:
            for msg in proto.rgb_sysex_chunks(rgb_items):
                self._send(msg)
        self.emit({"type": "grid", "pads": list(self.pads), "tracks": list(self.tracks), "scenes": list(self.scenes)})
