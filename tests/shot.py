#!/usr/bin/env python3
"""One-shot WebKit render of the local UI (verification helper)."""
from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8770/"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "ui.png")
W = int(sys.argv[3]) if len(sys.argv) > 3 else 1440
H = int(sys.argv[4]) if len(sys.argv) > 4 else 900


def main() -> int:
    win = Gtk.Window(title="shot")
    win.set_default_size(W, H)
    view = WebKit2.WebView()
    win.add(view)
    win.show_all()
    status = {"ok": False}

    def fail(msg: str) -> bool:
        print("FAIL", msg, file=sys.stderr)
        Gtk.main_quit()
        return False

    def saved(web, result, _) -> None:
        try:
            surface = view.get_snapshot_finish(result)
        except Exception as exc:  # noqa: BLE001
            fail(str(exc))
            return
        surface.write_to_png(str(OUT))
        print(f"wrote {OUT} {surface.get_width()}x{surface.get_height()}")
        status["ok"] = True
        Gtk.main_quit()

    def snap() -> bool:
        view.get_snapshot(
            WebKit2.SnapshotRegion.FULL_DOCUMENT,
            WebKit2.SnapshotOptions.NONE,
            None,
            saved,
            None,
        )
        return False

    def on_load(_web, event) -> None:
        if event == WebKit2.LoadEvent.FINISHED:
            GLib.timeout_add(1200, snap)

    view.connect("load-changed", on_load)
    GLib.timeout_add(15000, lambda: fail("timeout"))
    view.load_uri(URL)
    Gtk.main()
    return 0 if status["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
