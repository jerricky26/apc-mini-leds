#!/usr/bin/env python3
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apc_mini import protocol as proto
from apc_mini.controller import Controller


class PaletteTests(unittest.TestCase):
    def test_palette_size(self) -> None:
        self.assertEqual(len(proto.PALETTE_HEX), 128)
        self.assertEqual(len(proto.PALETTE_RGB), 128)
        self.assertEqual(proto.PALETTE_HEX[5], "#FF0000")
        self.assertEqual(proto.PALETTE_HEX[0], "#000000")
        self.assertEqual(proto.PALETTE_RGB[3], (255, 255, 255))

    def test_nearest_exact(self) -> None:
        self.assertEqual(proto.nearest_palette(255, 0, 0), 5)
        self.assertEqual(proto.nearest_palette(0, 255, 0), 21)
        self.assertEqual(proto.nearest_palette(0, 0, 255), 45)

    def test_pad_note(self) -> None:
        self.assertEqual(proto.pad_note(0, 0), 0)
        self.assertEqual(proto.pad_note(7, 7), 63)
        self.assertEqual(proto.note_to_row_col(56), (7, 0))


class SysexTests(unittest.TestCase):
    def test_intro(self) -> None:
        msg = proto.intro_sysex()
        self.assertEqual(msg[0], 0xF0)
        self.assertEqual(msg[-1], 0xF7)
        self.assertEqual(msg[1], 0x47)
        self.assertEqual(msg[3], 0x4F)
        self.assertEqual(msg[4], 0x60)
        self.assertEqual(len(msg), 12)

    def test_rgb_one_matches_protocol_example_shape(self) -> None:
        msg = proto.rgb_sysex_one(8, 0, 200, 180)
        self.assertEqual(msg[0], 0xF0)
        self.assertEqual(msg[4], 0x24)
        self.assertEqual(msg[5], 0x00)
        self.assertEqual(msg[6], 0x08)
        self.assertEqual(msg[7], 8)
        self.assertEqual(msg[8], 8)
        # 200 = 128+72 -> msb 1, lsb 72
        self.assertEqual(tuple(msg[9:15]), (0, 0, 1, 72, 1, 52))
        self.assertEqual(msg[-1], 0xF7)

    def test_rgb_grid_length(self) -> None:
        colors = [(i, 0, 0) for i in range(64)]
        msg = proto.rgb_sysex_grid(colors)
        body = 8 * 64
        msb, lsb = proto.length_msb_lsb(body)
        self.assertEqual(msg[5], msb)
        self.assertEqual(msg[6], lsb)
        self.assertEqual(len(msg), 8 + body)  # header 7 + F7 = 8 extra

    def test_rgb_grid_chunks_cover_all_pads(self) -> None:
        colors = [(i, 0, 0) for i in range(64)]
        msgs = proto.rgb_sysex_grid_chunks(colors)
        self.assertEqual(len(msgs), 8)
        notes = []
        for msg in msgs:
            self.assertEqual(msg[0], 0xF0)
            self.assertEqual(msg[-1], 0xF7)
            self.assertLessEqual(msg[6], 127)
            self.assertEqual(msg[5], 0)  # data length fits in 7 bits
            body = msg[7:-1]
            self.assertEqual(len(body), 8 * 8)
            for i in range(0, len(body), 8):
                notes.append(body[i])
        self.assertEqual(notes, list(range(64)))

    def test_note_on_channel(self) -> None:
        self.assertEqual(proto.pad_palette_msg(0, 5, 6), b"\x96\x00\x05")
        self.assertEqual(proto.button_msg(0x64, 1), b"\x90\x64\x01")


class ParserTests(unittest.TestCase):
    def test_note_and_cc(self) -> None:
        p = proto.MidiParser()
        events = list(p.feed(bytes([0x90, 0x00, 0x7F, 0x80, 0x00, 0x00, 0xB0, 0x30, 0x40])))
        self.assertEqual(events[0], ("note_on", 0, 0, 127))
        self.assertEqual(events[1], ("note_off", 0, 0, 0))
        self.assertEqual(events[2], ("cc", 0, 0x30, 0x40))

    def test_running_status(self) -> None:
        p = proto.MidiParser()
        events = list(p.feed(bytes([0x90, 0x01, 0x40, 0x02, 0x00])))
        self.assertEqual(events[0], ("note_on", 0, 1, 64))
        self.assertEqual(events[1], ("note_off", 0, 2, 0))

    def test_sysex(self) -> None:
        p = proto.MidiParser()
        raw = bytes([0xF0, 0x47, 0x7F, 0x4F, 0x61, 0x00, 0x04, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xF7])
        events = list(p.feed(raw))
        self.assertEqual(events[0][0], "sysex")
        faders = proto.parse_intro_reply(events[0][1])
        self.assertEqual(faders, [1, 2, 3, 4, 5, 6, 7, 8, 9])


class ControllerDemoTests(unittest.TestCase):
    def test_demo_fill_and_blackout(self) -> None:
        ctl = Controller()
        self.assertTrue(ctl.connect(demo=True)["ok"])
        ctl.set_color_vel(5)
        ctl.fill()
        self.assertTrue(all(p["on"] for p in ctl.pads))
        self.assertEqual(ctl.pads[0]["hex"], "#FF0000")
        ctl.blackout()
        self.assertTrue(all(not p["on"] for p in ctl.pads))
        ctl.paint_pad(63)
        self.assertTrue(ctl.pads[63]["on"])
        ctl.close()


if __name__ == "__main__":
    unittest.main()
