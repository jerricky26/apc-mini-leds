"""AKAI APC mini mk2 MIDI protocol (communications protocol v1.0).

Pad notes 0-63 are the 8x8 RGB matrix with note 0 at bottom-left
(hardware view). Track buttons 0x64-0x6B are red. Scene launch
0x70-0x77 are green. Shift is 0x7A (no LED). Faders are CC 0x30-0x38.
"""

from __future__ import annotations

from typing import Iterable, Sequence

MANUFACTURER_ID = 0x47
PRODUCT_ID = 0x4F
DEVICE_BROADCAST = 0x7F

MSG_RGB = 0x24
MSG_INTRO = 0x60
MSG_INTRO_REPLY = 0x61

PAD_COUNT = 64
GRID = 8
TRACK_NOTES = tuple(range(0x64, 0x6C))  # 100-107
SCENE_NOTES = tuple(range(0x70, 0x78))  # 112-119
SHIFT_NOTE = 0x7A
FADER_CCS = tuple(range(0x30, 0x39))  # 48-56, last is master

# MIDI channel 0-15 selects pad LED behaviour (protocol table).
BEHAVIORS: tuple[tuple[int, str, str], ...] = (
    (0, "solid", "10%"),
    (1, "solid", "25%"),
    (2, "solid", "50%"),
    (3, "solid", "65%"),
    (4, "solid", "75%"),
    (5, "solid", "90%"),
    (6, "solid", "100%"),
    (7, "pulse", "1/16"),
    (8, "pulse", "1/8"),
    (9, "pulse", "1/4"),
    (10, "pulse", "1/2"),
    (11, "blink", "1/24"),
    (12, "blink", "1/16"),
    (13, "blink", "1/8"),
    (14, "blink", "1/4"),
    (15, "blink", "1/2"),
)

SOLID_FULL = 6
BUTTON_OFF = 0
BUTTON_ON = 1
BUTTON_BLINK = 2

TRACK_LABELS = ("PAINT", "ERASE", "TOGL", "PICK", "FILL", "RND", "OFF", "ID")
SCENE_LABELS = ("PAINT", "RBOW", "PLSM", "FIRE", "RAIN", "STAR", "SCAN", "LIFE")

# Official 128-color velocity palette from the communications protocol.
PALETTE_HEX: tuple[str, ...] = (
    "#000000", "#1E1E1E", "#7F7F7F", "#FFFFFF", "#FF4C4C", "#FF0000", "#590000", "#190000",
    "#FFBD6C", "#FF5400", "#591D00", "#271B00", "#FFFF4C", "#FFFF00", "#595900", "#191900",
    "#88FF4C", "#54FF00", "#1D5900", "#142B00", "#4CFF4C", "#00FF00", "#005900", "#001900",
    "#4CFF5E", "#00FF19", "#00590D", "#001902", "#4CFF88", "#00FF55", "#00591D", "#001F12",
    "#4CFFB7", "#00FF99", "#005935", "#001912", "#4CC3FF", "#00A9FF", "#004152", "#001019",
    "#4C88FF", "#0055FF", "#001D59", "#000819", "#4C4CFF", "#0000FF", "#000059", "#000019",
    "#874CFF", "#5400FF", "#190064", "#0F0030", "#FF4CFF", "#FF00FF", "#590059", "#190019",
    "#FF4C87", "#FF0054", "#59001D", "#220013", "#FF1500", "#993500", "#795100", "#436400",
    "#033900", "#005735", "#00547F", "#0000FF", "#00454F", "#2500CC", "#7F7F7F", "#202020",
    "#FF0000", "#BDFF2D", "#AFED06", "#64FF09", "#108B00", "#00FF87", "#00A9FF", "#002AFF",
    "#3F00FF", "#7A00FF", "#B21A7D", "#402100", "#FF4A00", "#88E106", "#72FF15", "#00FF00",
    "#3BFF26", "#59FF71", "#38FFCC", "#5B8AFF", "#3151C6", "#877FE9", "#D31DFF", "#FF005D",
    "#FF7F00", "#B9B000", "#90FF00", "#835D07", "#392B00", "#144C10", "#0D5038", "#15152A",
    "#16205A", "#693C1C", "#A8000A", "#DE513D", "#D86A1C", "#FFE126", "#9EE12F", "#67B50F",
    "#1E1E30", "#DCFF6B", "#80FFBD", "#9A99FF", "#8E66FF", "#404040", "#757575", "#E0FFFF",
    "#A00000", "#350000", "#1AD000", "#074200", "#B9B000", "#3F3100", "#B35F00", "#4B1502",
)

NAMED_COLORS: tuple[tuple[str, int], ...] = (
    ("Off", 0),
    ("White", 3),
    ("Red", 5),
    ("Orange", 9),
    ("Yellow", 13),
    ("Lime", 17),
    ("Green", 21),
    ("Mint", 29),
    ("Cyan", 33),
    ("Sky", 37),
    ("Blue", 45),
    ("Purple", 49),
    ("Magenta", 53),
    ("Pink", 57),
    ("Amber", 96),
)


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    h = color.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"expected #RRGGBB, got {color!r}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{int(r) & 255:02X}{int(g) & 255:02X}{int(b) & 255:02X}"


PALETTE_RGB: tuple[tuple[int, int, int], ...] = tuple(hex_to_rgb(h) for h in PALETTE_HEX)


def pad_note(row: int, col: int) -> int:
    """row 0 is the bottom row of the hardware."""
    if not 0 <= row < GRID or not 0 <= col < GRID:
        raise ValueError("row/col out of range")
    return row * GRID + col


def note_to_row_col(note: int) -> tuple[int, int]:
    note = int(note) & 63
    return divmod(note, GRID)


def clamp7(value: int) -> int:
    return max(0, min(127, int(value)))


def clamp8(value: int) -> int:
    return max(0, min(255, int(value)))


def color_msb_lsb(value: int) -> tuple[int, int]:
    """Pack an 8-bit component into MIDI 7-bit MSB/LSB."""
    v = clamp8(value)
    return (v >> 7) & 0x01, v & 0x7F


def length_msb_lsb(n: int) -> tuple[int, int]:
    """14-bit SysEx data-length field used by Akai."""
    n = max(0, int(n))
    return (n >> 7) & 0x7F, n & 0x7F


def nearest_palette(r: int, g: int, b: int) -> int:
    best_i = 0
    best_d = 1 << 30
    for i, (pr, pg, pb) in enumerate(PALETTE_RGB):
        d = (r - pr) * (r - pr) + (g - pg) * (g - pg) + (b - pb) * (b - pb)
        if d < best_d:
            best_d = d
            best_i = i
            if d == 0:
                return i
    return best_i


def note_on(channel: int, note: int, velocity: int) -> bytes:
    return bytes((0x90 | (int(channel) & 0x0F), clamp7(note), clamp7(velocity)))


def pad_palette_msg(note: int, velocity: int, channel: int = SOLID_FULL) -> bytes:
    return note_on(channel, note, velocity)


def button_msg(note: int, velocity: int) -> bytes:
    return note_on(0, note, velocity)


def intro_sysex(version: tuple[int, int, int] = (1, 0, 0)) -> bytes:
    major, minor, bugfix = version
    return bytes(
        (
            0xF0,
            MANUFACTURER_ID,
            DEVICE_BROADCAST,
            PRODUCT_ID,
            MSG_INTRO,
            0x00,
            0x04,
            0x00,
            clamp7(major),
            clamp7(minor),
            clamp7(bugfix),
            0xF7,
        )
    )


def device_inquiry() -> bytes:
    return bytes((0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7))


def rgb_sysex(pads: Sequence[tuple[int, int, int, int, int]]) -> bytes:
    """pads: iterable of (start, end, r, g, b). start/end are pad notes 0-63."""
    if not pads:
        return b""
    body = bytearray()
    for start, end, r, g, b in pads:
        rm, rl = color_msb_lsb(r)
        gm, gl = color_msb_lsb(g)
        bm, bl = color_msb_lsb(b)
        body.extend(
            (
                clamp7(start),
                clamp7(end),
                rm,
                rl,
                gm,
                gl,
                bm,
                bl,
            )
        )
    msb, lsb = length_msb_lsb(len(body))
    return bytes((0xF0, MANUFACTURER_ID, DEVICE_BROADCAST, PRODUCT_ID, MSG_RGB, msb, lsb)) + bytes(body) + bytes((0xF7,))


def rgb_sysex_one(note: int, r: int, g: int, b: int) -> bytes:
    n = clamp7(note)
    return rgb_sysex(((n, n, r, g, b),))


def rgb_sysex_range(start: int, end: int, r: int, g: int, b: int) -> bytes:
    return rgb_sysex(((clamp7(start), clamp7(end), r, g, b),))


# Keep each RGB SysEx data payload under 128 bytes so the 14-bit length
# field is unambiguous and USB-MIDI bulk buffers (often ~256 bytes) cannot
# truncate the top rows (notes 32-63).
RGB_SYSEX_PAD_CHUNK = 8


def rgb_sysex_chunks(
    pads: Sequence[tuple[int, int, int, int, int]],
    chunk: int = RGB_SYSEX_PAD_CHUNK,
) -> list[bytes]:
    """Split pad RGB updates into several SysEx messages."""
    items = list(pads)
    if not items:
        return []
    size = max(1, int(chunk))
    return [rgb_sysex(items[i : i + size]) for i in range(0, len(items), size)]


def rgb_sysex_grid(colors: Sequence[tuple[int, int, int]]) -> bytes:
    if len(colors) != PAD_COUNT:
        raise ValueError("expected 64 colors")
    items = [(i, i, r, g, b) for i, (r, g, b) in enumerate(colors)]
    return rgb_sysex(items)


def rgb_sysex_grid_chunks(colors: Sequence[tuple[int, int, int]]) -> list[bytes]:
    if len(colors) != PAD_COUNT:
        raise ValueError("expected 64 colors")
    items = [(i, i, r, g, b) for i, (r, g, b) in enumerate(colors)]
    return rgb_sysex_chunks(items)


def hsv_to_rgb(h: float, s: float, v: float) -> tuple[int, int, int]:
    h = h % 1.0
    s = max(0.0, min(1.0, s))
    v = max(0.0, min(1.0, v))
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    i %= 6
    if i == 0:
        r, g, b = v, t, p
    elif i == 1:
        r, g, b = q, v, p
    elif i == 2:
        r, g, b = p, v, t
    elif i == 3:
        r, g, b = p, q, v
    elif i == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return int(r * 255 + 0.5), int(g * 255 + 0.5), int(b * 255 + 0.5)


def scale_rgb(rgb: tuple[int, int, int], brightness: float) -> tuple[int, int, int]:
    b = max(0.0, min(1.0, float(brightness)))
    return tuple(clamp8(c * b) for c in rgb)  # type: ignore[return-value]


def parse_intro_reply(data: bytes) -> list[int] | None:
    """Return 9 fader values if this looks like an intro reply."""
    if len(data) < 8 or data[0] != 0xF0 or data[-1] != 0xF7:
        return None
    if data[1] != MANUFACTURER_ID or data[3] != PRODUCT_ID or data[4] != MSG_INTRO_REPLY:
        return None
    payload = list(data[7:-1])
    if len(payload) >= 9:
        return [clamp7(x) for x in payload[:9]]
    return [clamp7(x) for x in payload]


class MidiParser:
    """Streaming parser for channel voice messages and SysEx."""

    def __init__(self) -> None:
        self._status = 0
        self._needed = 0
        self._data: list[int] = []
        self._sysex: list[int] | None = None

    def feed(self, chunk: bytes) -> Iterable[tuple]:
        for byte in chunk:
            yield from self._push(byte)

    def _push(self, byte: int) -> Iterable[tuple]:
        if self._sysex is not None:
            self._sysex.append(byte)
            if byte == 0xF7:
                msg = bytes(self._sysex)
                self._sysex = None
                yield ("sysex", msg)
            elif byte >= 0x80:
                # truncated sysex; resync
                self._sysex = None
                yield from self._push(byte)
            return

        if byte == 0xF0:
            self._sysex = [0xF0]
            self._status = 0
            self._data = []
            return

        if byte >= 0x80:
            if 0xF8 <= byte <= 0xFF:
                return
            self._status = byte
            self._data = []
            cmd = byte & 0xF0
            if cmd in (0xC0, 0xD0) or byte in (0xF1, 0xF3):
                self._needed = 1
            elif byte == 0xF2:
                self._needed = 2
            elif byte in (0xF4, 0xF5, 0xF6, 0xF7):
                self._needed = 0
            else:
                self._needed = 2
            return

        if self._status == 0:
            return

        self._data.append(byte)
        if len(self._data) < self._needed:
            return

        status = self._status
        cmd = status & 0xF0
        ch = status & 0x0F
        data = self._data
        self._data = []

        if cmd == 0x90:
            vel = data[1]
            if vel == 0:
                yield ("note_off", ch, data[0], 0)
            else:
                yield ("note_on", ch, data[0], vel)
        elif cmd == 0x80:
            yield ("note_off", ch, data[0], data[1])
        elif cmd == 0xB0:
            yield ("cc", ch, data[0], data[1])
        elif cmd == 0xA0:
            yield ("aftertouch", ch, data[0], data[1])
        elif cmd == 0xE0:
            yield ("pitch", ch, data[0] | (data[1] << 7))
        elif cmd == 0xC0:
            yield ("program", ch, data[0])
        elif cmd == 0xD0:
            yield ("channel_pressure", ch, data[0])
