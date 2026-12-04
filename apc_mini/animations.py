"""Frame generators for the 8x8 RGB matrix."""

from __future__ import annotations

import math
import random
import threading
import time
from typing import TYPE_CHECKING

from . import protocol as proto

if TYPE_CHECKING:
    from .controller import Controller

EFFECTS = (
    "paint",
    "rainbow",
    "plasma",
    "fire",
    "rain",
    "sparkle",
    "scanner",
    "life",
    "ripple",
    "vu",
    "spiral",
    "breathe",
    "strobe",
    "wipe",
)


class Animator(threading.Thread):
    def __init__(self, ctl: Controller, fps: float = 24.0) -> None:
        super().__init__(daemon=True, name="apc-anim")
        self.ctl = ctl
        self.fps = fps
        self._stop = threading.Event()
        self._heat = [0.0] * 64
        self._life = [0] * 64
        self._life_init = False
        self._ripples: list[tuple[int, int, float]] = []  # col, row, t0
        self._drops: list[list[float]] = [[] for _ in range(8)]
        self._last_effect = "paint"
        self._strobe_on = True
        self._last_pad = -1

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        t0 = time.perf_counter()
        while not self._stop.is_set():
            frame_start = time.perf_counter()
            t = frame_start - t0
            effect = self.ctl.effect
            if effect != self._last_effect:
                self._reset(effect)
                self._last_effect = effect
            if effect != "paint":
                try:
                    colors = self.render(effect, t)
                    use_rgb = effect in ("plasma", "fire", "ripple")
                    self.ctl.apply_grid_rgb(colors, use_rgb=use_rgb)
                except Exception:
                    pass
            dt = time.perf_counter() - frame_start
            self._stop.wait(max(0.0, (1.0 / self.fps) - dt))

    def _reset(self, effect: str) -> None:
        self._heat = [0.0] * 64
        self._drops = [[] for _ in range(8)]
        self._ripples.clear()
        if effect == "life":
            self._life = [1 if self.ctl.pads[i]["on"] else 0 for i in range(64)]
            if sum(self._life) == 0:
                self._life = [1 if random.random() < 0.28 else 0 for _ in range(64)]
            self._life_init = True
        else:
            self._life_init = False

    def render(self, effect: str, t: float) -> list[tuple[int, int, int]]:
        speed = self.ctl.effect_speed
        intensity = self.ctl.effect_intensity
        fn = {
            "rainbow": self._rainbow,
            "plasma": self._plasma,
            "fire": self._fire,
            "rain": self._rain,
            "sparkle": self._sparkle,
            "scanner": self._scanner,
            "life": self._life_step,
            "ripple": self._ripple,
            "vu": self._vu,
            "spiral": self._spiral,
            "breathe": self._breathe,
            "strobe": self._strobe,
            "wipe": self._wipe,
        }.get(effect)
        if fn is None:
            return [(0, 0, 0)] * 64
        return fn(t * speed, intensity)

    def note_event(self, note: int, pressed: bool) -> None:
        if not pressed:
            return
        row, col = proto.note_to_row_col(note)
        self._ripples.append((col, row, time.perf_counter()))
        self._last_pad = note
        if self.ctl.effect == "life":
            self._life[note] = 0 if self._life[note] else 1

    def _rainbow(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        out = []
        for i in range(64):
            row, col = divmod(i, 8)
            hue = (col / 8.0 + row / 16.0 + t * 0.18) % 1.0
            out.append(proto.hsv_to_rgb(hue, 1.0, 0.35 + 0.65 * intensity))
        return out

    def _plasma(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        out = []
        for i in range(64):
            row, col = divmod(i, 8)
            x, y = col / 7.0, row / 7.0
            v = math.sin((x * 4.0) + t * 1.7)
            v += math.sin((y * 4.0) + t * 1.3)
            v += math.sin(((x + y) * 3.0) + t * 0.9)
            v += math.sin(math.sqrt((x - 0.5) ** 2 + (y - 0.5) ** 2) * 8.0 + t)
            hue = (v / 8.0 + 0.5 + t * 0.05) % 1.0
            out.append(proto.hsv_to_rgb(hue, 0.85, 0.25 + 0.75 * intensity))
        return out

    def _fire(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        # Bottom row is hardware row 0.
        for col in range(8):
            self._heat[col] = 180 + random.random() * 75 * intensity
        for row in range(1, 8):
            for col in range(8):
                src = (row - 1) * 8 + col
                spread = self._heat[src]
                if col > 0:
                    spread += self._heat[src - 1]
                if col < 7:
                    spread += self._heat[src + 1]
                cool = 18 + random.random() * 22
                self._heat[row * 8 + col] = max(0.0, spread / 3.1 - cool)
        out = []
        for i in range(64):
            h = max(0.0, min(255.0, self._heat[i]))
            if h < 8:
                out.append((0, 0, 0))
            elif h < 90:
                out.append((int(h * 2.2), int(h * 0.15), 0))
            elif h < 170:
                out.append((255, int((h - 90) * 2.4), 0))
            else:
                out.append((255, 220, int((h - 170) * 2.5)))
        return out

    def _rain(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        if random.random() < 0.18 + 0.45 * intensity:
            col = random.randrange(8)
            self._drops[col].append(7.4)
        grid = [[(0, 0, 0)] * 8 for _ in range(8)]
        for col in range(8):
            nxt = []
            for y in self._drops[col]:
                row = int(y)
                if 0 <= row < 8:
                    grid[row][col] = proto.hsv_to_rgb(0.52 + (7 - row) * 0.02, 0.85, 1.0)
                    if row + 1 < 8:
                        grid[row + 1][col] = proto.hsv_to_rgb(0.55, 0.7, 0.25)
                y -= 0.28 + 0.35 * intensity
                if y > -1:
                    nxt.append(y)
            self._drops[col] = nxt
        out = []
        for row in range(8):
            for col in range(8):
                out.append(grid[row][col])
        return out

    def _sparkle(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        out = [(0, 0, 0)] * 64
        n = 4 + int(10 * intensity)
        hue = (t * 0.07) % 1.0
        for _ in range(n):
            i = random.randrange(64)
            out[i] = proto.hsv_to_rgb(hue + random.random() * 0.08, 0.4, 1.0)
        return out

    def _scanner(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        pos = (math.sin(t * 2.2) * 0.5 + 0.5) * 7.0
        out = []
        r, g, b = self.ctl.color_rgb
        if r == g == b == 0:
            r, g, b = 255, 16, 8
        for i in range(64):
            row, col = divmod(i, 8)
            d = abs(col - pos)
            v = max(0.0, 1.0 - d / (1.2 + (1 - intensity)))
            if abs(row - 3.5) > 3:
                v *= 0.6
            out.append((int(r * v), int(g * v), int(b * v)))
        return out

    def _life_step(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        # Step at a lower rate than fps.
        if not hasattr(self, "_life_t"):
            self._life_t = 0.0
        if t - self._life_t > 0.28:
            self._life_t = t
            nxt = [0] * 64
            for i in range(64):
                row, col = divmod(i, 8)
                n = 0
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        rr, cc = row + dr, col + dc
                        if 0 <= rr < 8 and 0 <= cc < 8 and self._life[rr * 8 + cc]:
                            n += 1
                alive = self._life[i]
                nxt[i] = 1 if (alive and n in (2, 3)) or (not alive and n == 3) else 0
            if sum(nxt) == 0:
                nxt = [1 if random.random() < 0.22 else 0 for _ in range(64)]
            self._life = nxt
        on = proto.PALETTE_RGB[self.ctl.color_vel or 21]
        off = (0, 0, 0)
        return [on if c else off for c in self._life]

    def _ripple(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        now = time.perf_counter()
        self._ripples = [r for r in self._ripples if now - r[2] < 2.4]
        out = [(0, 0, 0) for _ in range(64)]
        hue0 = (now * 0.12) % 1.0
        for col0, row0, t_start in self._ripples:
            age = now - t_start
            radius = age * (5.5 + 4.0 * intensity)
            for i in range(64):
                row, col = divmod(i, 8)
                d = math.hypot(col - col0, row - row0)
                band = abs(d - radius)
                if band < 1.15:
                    v = max(0.0, 1.0 - band) * max(0.0, 1.0 - age / 2.4)
                    r, g, b = proto.hsv_to_rgb((hue0 + d * 0.08) % 1.0, 0.9, v)
                    or_, og, ob = out[i]
                    out[i] = (min(255, or_ + r), min(255, og + g), min(255, ob + b))
        return out

    def _vu(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        out = [(0, 0, 0)] * 64
        for col in range(8):
            level = self.ctl.faders[col] / 127.0
            if self.ctl.map_faders is False and max(self.ctl.faders[:8]) == 0:
                level = (math.sin(t * 2.4 + col * 0.7) * 0.5 + 0.5) * intensity
            n = int(level * 8 + 0.4)
            for row in range(n):
                if row < 4:
                    rgb = proto.PALETTE_RGB[21]
                elif row < 6:
                    rgb = proto.PALETTE_RGB[13]
                else:
                    rgb = proto.PALETTE_RGB[5]
                out[row * 8 + col] = rgb
        return out

    def _spiral(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        out = []
        for i in range(64):
            row, col = divmod(i, 8)
            ang = math.atan2(row - 3.5, col - 3.5)
            rad = math.hypot(col - 3.5, row - 3.5)
            hue = (ang / (2 * math.pi) + rad * 0.12 + t * 0.22) % 1.0
            v = 0.25 + 0.75 * intensity
            out.append(proto.hsv_to_rgb(hue, 1.0, v))
        return out

    def _breathe(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        v = (math.sin(t * 2.0) * 0.5 + 0.5) * (0.2 + 0.8 * intensity)
        r, g, b = self.ctl.color_rgb
        if r == g == b == 0:
            r, g, b = proto.PALETTE_RGB[45]
        rgb = (int(r * v), int(g * v), int(b * v))
        return [rgb] * 64

    def _strobe(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        on = (int(t * (4 + 10 * intensity)) % 2) == 0
        rgb = self.ctl.color_rgb if on else (0, 0, 0)
        if on and rgb == (0, 0, 0):
            rgb = proto.PALETTE_RGB[3]
        return [rgb] * 64

    def _wipe(self, t: float, intensity: float) -> list[tuple[int, int, int]]:
        pos = (t * 3.0) % 16.0
        out = []
        r, g, b = self.ctl.color_rgb
        if r == g == b == 0:
            r, g, b = proto.PALETTE_RGB[33]
        for i in range(64):
            row, col = divmod(i, 8)
            d = abs((col + row) - pos)
            v = max(0.0, 1.0 - d / 2.2) * intensity
            out.append((int(r * v), int(g * v), int(b * v)))
        return out
