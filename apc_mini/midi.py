"""ALSA RawMIDI port for the APC mini mk2 Control endpoint."""

from __future__ import annotations

import errno
import re
import subprocess
import threading
import time
from ctypes import (
    CDLL,
    POINTER,
    Structure,
    byref,
    c_char_p,
    c_int,
    c_short,
    c_size_t,
    c_ssize_t,
    c_uint,
    c_void_p,
    create_string_buffer,
)
from pathlib import Path
from typing import Callable

from .protocol import MidiParser

SND_RAWMIDI_NONBLOCK = 2
EAGAIN = errno.EAGAIN


class _Pollfd(Structure):
    _fields_ = (("fd", c_int), ("events", c_short), ("revents", c_short))


def _alsa() -> CDLL:
    lib = CDLL("libasound.so.2")
    lib.snd_rawmidi_open.argtypes = [POINTER(c_void_p), POINTER(c_void_p), c_char_p, c_int]
    lib.snd_rawmidi_open.restype = c_int
    lib.snd_rawmidi_close.argtypes = [c_void_p]
    lib.snd_rawmidi_close.restype = c_int
    lib.snd_rawmidi_write.argtypes = [c_void_p, c_void_p, c_size_t]
    lib.snd_rawmidi_write.restype = c_ssize_t
    lib.snd_rawmidi_read.argtypes = [c_void_p, c_void_p, c_size_t]
    lib.snd_rawmidi_read.restype = c_ssize_t
    lib.snd_rawmidi_nonblock.argtypes = [c_void_p, c_int]
    lib.snd_rawmidi_nonblock.restype = c_int
    lib.snd_rawmidi_drain.argtypes = [c_void_p]
    lib.snd_rawmidi_drain.restype = c_int
    lib.snd_strerror.argtypes = [c_int]
    lib.snd_strerror.restype = c_char_p
    lib.snd_rawmidi_poll_descriptors_count.argtypes = [c_void_p]
    lib.snd_rawmidi_poll_descriptors_count.restype = c_int
    lib.snd_rawmidi_poll_descriptors.argtypes = [c_void_p, POINTER(_Pollfd), c_uint]
    lib.snd_rawmidi_poll_descriptors.restype = c_int
    return lib


def _strerror(lib: CDLL, err: int) -> str:
    s = lib.snd_strerror(err)
    if not s:
        return f"ALSA error {err}"
    return s.decode("utf-8", "replace")


def list_apc_ports() -> list[tuple[str, str]]:
    """Return (hw:x,y,z, description) for APC mini mk2 Control ports."""
    found: list[tuple[str, str]] = []
    try:
        text = subprocess.check_output(["amidi", "-l"], text=True, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        text = ""
    for line in text.splitlines():
        if "APC" not in line and "apc" not in line.lower():
            continue
        match = re.search(r"(hw:\S+)", line)
        if not match:
            continue
        hw = match.group(1)
        if "Notes" in line:
            continue
        desc = line.split(hw, 1)[-1].strip() or "APC mini mk2 Control"
        found.append((hw, desc))
    if found:
        return found

    cards = Path("/proc/asound/cards")
    if cards.is_file():
        blob = cards.read_text(encoding="utf-8", errors="replace")
        if re.search(r"APC|mk2", blob, re.I):
            for candidate in ("hw:mk2,0,0", "hw:1,0,0"):
                found.append((candidate, "APC mini mk2 Control"))
    return found


class AlsaRawMidi:
    def __init__(self, hw: str) -> None:
        self.hw = hw
        self.name = hw
        self._lib = _alsa()
        self._in = c_void_p()
        self._out = c_void_p()
        self._lock = threading.Lock()
        err = self._lib.snd_rawmidi_open(byref(self._in), byref(self._out), hw.encode(), 0)
        if err < 0:
            raise OSError(err, f"open {hw}: {_strerror(self._lib, err)}")
        self._lib.snd_rawmidi_nonblock(self._in, 1)
        self._closed = False

    def write(self, data: bytes) -> int:
        if self._closed or not data:
            return 0
        sent = 0
        with self._lock:
            while sent < len(data):
                remain = data[sent:]
                buf = create_string_buffer(bytes(remain), len(remain))
                n = int(self._lib.snd_rawmidi_write(self._out, buf, len(remain)))
                if n in (-EAGAIN, -11):
                    time.sleep(0.001)
                    continue
                if n < 0:
                    raise OSError(n, f"write: {_strerror(self._lib, n)}")
                if n == 0:
                    time.sleep(0.001)
                    continue
                sent += n
            self._lib.snd_rawmidi_drain(self._out)
        return sent

    def read(self, nbytes: int = 256) -> bytes:
        if self._closed:
            return b""
        buf = create_string_buffer(nbytes)
        n = self._lib.snd_rawmidi_read(self._in, buf, nbytes)
        if n == -EAGAIN or n == -11:
            return b""
        if n < 0:
            raise OSError(int(n), f"read: {_strerror(self._lib, int(n))}")
        return buf.raw[: int(n)]

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._lib.snd_rawmidi_close(self._in)
        except Exception:
            pass
        try:
            self._lib.snd_rawmidi_close(self._out)
        except Exception:
            pass


class DummyMidi:
    """Loopback port used when no hardware is attached."""

    def __init__(self) -> None:
        self.hw = "dummy"
        self.name = "dummy (no APC attached)"
        self._q: list[bytes] = []

    def write(self, data: bytes) -> int:
        return len(data)

    def read(self, nbytes: int = 256) -> bytes:
        return b""

    def close(self) -> None:
        return


class MidiReader(threading.Thread):
    def __init__(self, port, on_event: Callable[[tuple], None], on_error: Callable[[str], None] | None = None) -> None:
        super().__init__(daemon=True, name="apc-midi-in")
        self.port = port
        self.on_event = on_event
        self.on_error = on_error or (lambda _m: None)
        self._stop = threading.Event()
        self._parser = MidiParser()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                chunk = self.port.read(512)
            except OSError as exc:
                self.on_error(str(exc))
                time.sleep(0.25)
                continue
            if not chunk:
                time.sleep(0.004)
                continue
            for event in self._parser.feed(chunk):
                self.on_event(event)
