"""GTK + WebKit shell around the local UI."""

from __future__ import annotations

import sys


def open_window(url: str, title: str = "APC Mini LEDs") -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gtk, WebKit2, Gdk

    win = Gtk.Window(title=title)
    win.set_default_size(1440, 900)
    win.set_position(Gtk.WindowPosition.CENTER)
    try:
        screen = Gdk.Screen.get_default()
        if screen is not None:
            css = Gtk.CssProvider()
            css.load_from_data(b"window { background-color: #0b0c10; }")
            Gtk.StyleContext.add_provider_for_screen(
                screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
    except Exception:
        pass

    web = WebKit2.WebView()
    settings = web.get_settings()
    settings.set_enable_developer_extras(True)
    settings.set_enable_javascript(True)
    try:
        settings.set_enable_smooth_scrolling(True)
    except Exception:
        pass
    web.load_uri(url)

    scroll = Gtk.ScrolledWindow()
    scroll.add(web)
    win.add(scroll)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    try:
        Gtk.main()
    except KeyboardInterrupt:
        return 0
    return 0


def gtk_available() -> bool:
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gtk, WebKit2  # noqa: F401

        return True
    except Exception:
        return False


def main(url: str) -> int:
    if not gtk_available():
        print("GTK/WebKit not available; use --web", file=sys.stderr)
        return 1
    return open_window(url)
