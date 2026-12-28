#!/usr/bin/env python3
"""Juno OS 1.0 — Frameless Multi-Window Wayland App Launcher (`juno-app <view>`).

Uses native Debian 13.8 GTK 4 + WebKitGTK 6.0 (`python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-webkit-6.0`)
to open independent frameless monochrome Liquid Glass windows (`chat`, `word`, `slides`,
`gallery`, `piano`, `settings`, `workspace`, `ledger`, `storyboard`, `study`, `translator`)
all connecting to the single shared loopback FastAPI daemon (`127.0.0.1`).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

_BRIDGE_ROOT = Path(__file__).resolve().parents[1]
if str(_BRIDGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_ROOT))

from daemon.config import (  # noqa: E402
    BridgeRuntimeConfig,
    load_bridge_config,
)

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
CLAM_PEARL_SVG_PATH = ASSETS_DIR / "juno-clam-pearl.svg"
PRELOAD_JS_PATH = Path(__file__).resolve().parent / "preload.js"


@dataclass(frozen=True)
class AppViewSpec:
    view_id: str
    page_id: str
    title: str
    width: int
    height: int
    open_settings: bool = False
    submode: str = ""


APP_VIEWS: dict[str, AppViewSpec] = {
    "chat": AppViewSpec("chat", "chat", "Juno Chat", 1132, 700),
    "word": AppViewSpec("word", "word", "Juno Word", 1294, 800),
    "slides": AppViewSpec("slides", "slides", "Juno Slides", 1294, 800),
    "gallery": AppViewSpec("gallery", "gallery", "Juno Gallery", 1294, 800),
    "piano": AppViewSpec("piano", "piano", "Juno Piano Studio", 1294, 800),
    "settings": AppViewSpec("settings", "landing", "Juno Settings", 1132, 740, open_settings=True),
    "workspace": AppViewSpec("workspace", "workspace", "Juno Tasks & Gantt", 1294, 800),
    "ledger": AppViewSpec("ledger", "ledger", "Juno Ledger", 1294, 800),
    "storyboard": AppViewSpec(
        "storyboard", "word", "Juno Storyboard", 1294, 800, submode="storyboard"
    ),
    "study": AppViewSpec("study", "study", "Juno Study", 1132, 700),
    "translator": AppViewSpec("translator", "translator", "Juno Translator", 1132, 700),
    "home": AppViewSpec("home", "landing", "Juno Home", 1294, 800),
}

THEME_HEADER_PALETTE: dict[str, tuple[str, str, str, bool]] = {
    "paul": ("#0a1329", "#e8f0fb", "#9fb9d8", False),
    "warm": ("#151236", "#fff1de", "#d6bccb", False),
    "golden": ("#070a47", "#fff0c2", "#dccb92", False),
    "far": ("#12101c", "#e9e6f5", "#aaa7c9", False),
    "cool": ("#0e1030", "#e9ecff", "#aeb4e8", False),
    "sill": ("#d6e2ee", "#102033", "#293d54", True),
    "paris": ("#070c17", "#e8f2fc", "#94afd0", False),
    "mirage": ("#0b0b0d", "#f0f0ed", "#9e9ea6", False),
    "lantern": ("#110a06", "#f2e3ce", "#bfa082", False),
    "cherry": ("#1a0c13", "#fff0eb", "#e0b0b8", False),
}


def build_preload_script(spec: AppViewSpec, *, is_compact: bool) -> str:
    template = PRELOAD_JS_PATH.read_text(encoding="utf-8")
    return (
        template.replace("__JUNO_INITIAL_PAGE__", json.dumps(spec.page_id))
        .replace("__JUNO_OPEN_SETTINGS__", "true" if spec.open_settings else "false")
        .replace("__JUNO_SUBMODE__", json.dumps(spec.submode))
        .replace("__JUNO_IS_COMPACT__", "true" if is_compact else "false")
        .replace("__JUNO_WINDOW_TITLE__", json.dumps(spec.title))
    )


def build_window_css(theme_key: str) -> str:
    bg, ink, muted, is_light = THEME_HEADER_PALETTE.get(
        theme_key, THEME_HEADER_PALETTE["cool"]
    )
    hairline = "rgba(16, 32, 51, 0.16)" if is_light else "rgba(255, 255, 255, 0.14)"
    hover = "rgba(16, 32, 51, 0.08)" if is_light else "rgba(255, 255, 255, 0.09)"
    capsule_bg = "rgba(255, 255, 255, 0.42)" if is_light else "rgba(255, 255, 255, 0.04)"
    return f"""
window, window.background {{
    background-color: {bg};
    color: {ink};
    font-family: "Inter", "Noto Sans", "Liberation Sans", sans-serif;
}}
button {{
    box-shadow: none;
    outline: none;
    background-image: none;
}}
.juno-app-frame {{
    background-color: {bg};
    border: 0.8px solid {hairline};
    border-radius: 12px;
}}
.juno-app-header {{
    background-color: {bg};
    border-bottom: 0.8px solid {hairline};
    padding: 4px 12px;
    min-height: 34px;
}}
.juno-app-title {{
    color: {muted};
    font-size: 12px;
    font-weight: 500;
}}
.juno-win-controls {{
    background-color: {capsule_bg};
    border: 0.8px solid {hairline};
    border-radius: 999px;
    padding: 2px 4px;
}}
.juno-win-btn {{
    background-color: transparent;
    border: none;
    border-radius: 999px;
    color: {muted};
    font-size: 11px;
    min-width: 24px;
    min-height: 20px;
    padding: 1px 6px;
}}
.juno-win-btn:hover {{
    background-color: {hover};
    color: {ink};
}}
"""


def probe_daemon_url(url: str, timeout: float = 0.6) -> bool:
    try:
        with urlopen(f"{url.rstrip('/')}/api/health", timeout=timeout) as resp:
            return resp.status == 200
    except (URLError, OSError, ValueError):
        return False


def resolve_daemon_url(cfg: BridgeRuntimeConfig, explicit_url: str | None = None) -> str:
    if explicit_url:
        return explicit_url.rstrip("/")
    if cfg.runtime_state_file.is_file():
        try:
            data = json.loads(cfg.runtime_state_file.read_text(encoding="utf-8"))
            url = str(data.get("url", "")).strip().rstrip("/")
            if url.startswith(("http://127.0.0.1:", "http://localhost:")):
                return url
        except Exception:
            pass
    port = cfg.port if cfg.port > 0 else 8000
    return f"http://{cfg.host}:{port}"


def ensure_daemon_running(cfg: BridgeRuntimeConfig, explicit_url: str | None = None) -> str:
    url = resolve_daemon_url(cfg, explicit_url)
    if probe_daemon_url(url):
        return url
    if explicit_url:
        return url

    # Auto-launch single shared loopback daemon if not already running
    launched = False
    for cmd in (
        ["systemctl", "--user", "start", "juno-bridge.service"],
        ["juno-bridge-daemon"],
    ):
        try:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            launched = True
            break
        except OSError:
            continue

    if launched:
        for _ in range(32):
            time.sleep(0.25)
            url = resolve_daemon_url(cfg, None)
            if probe_daemon_url(url, timeout=0.4):
                return url
    return url


def copy_to_wayland_clipboard(text: str) -> bool:
    try:
        proc = subprocess.Popen(
            ["wl-copy"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.communicate(text.encode("utf-8"), timeout=2.0)
        return proc.returncode == 0
    except Exception:
        return False


def launch_webkit_window(spec: AppViewSpec, cfg: BridgeRuntimeConfig, url: str) -> int:
    # VirtualBox VMSVGA safe rendering defaults (full hardware accel preserved on bare metal)
    if cfg.is_virtualbox:
        os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        os.environ.setdefault("GSK_RENDERER", "cairo")

    import gi  # type: ignore[import-not-found]

    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gdk, Gio, Gtk, WebKit  # type: ignore[import-not-found]

    app = Gtk.Application(
        application_id="org.junoos.app",
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )

    def on_activate(gtk_app: Any) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_string(build_window_css(cfg.active_theme))
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        win = Gtk.ApplicationWindow(application=gtk_app)
        win.set_title(spec.title)
        win.set_default_size(spec.width, spec.height)
        win.set_decorated(False)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        frame.add_css_class("juno-app-frame")

        # Native Wayland draggable smoked Liquid Glass titlebar
        handle = Gtk.WindowHandle()
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.add_css_class("juno-app-header")

        if CLAM_PEARL_SVG_PATH.is_file():
            logo = Gtk.Image.new_from_file(str(CLAM_PEARL_SVG_PATH))
            logo.set_pixel_size(18)
            header.append(logo)

        title_lbl = Gtk.Label(label=spec.title)
        title_lbl.add_css_class("juno-app-title")
        header.append(title_lbl)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        spacer.set_hexpand(True)
        header.append(spacer)

        # Monochrome flat Liquid Glass controls (-, [], x) — zero macOS 3-color traffic lights
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        controls.add_css_class("juno-win-controls")

        btn_min = Gtk.Button(label="-")
        btn_min.add_css_class("juno-win-btn")
        btn_min.connect("clicked", lambda _b: win.minimize())
        controls.append(btn_min)

        btn_max = Gtk.Button(label="[]")
        btn_max.add_css_class("juno-win-btn")

        def toggle_max(_btn: Any = None) -> bool:
            if win.is_maximized():
                win.unmaximize()
                return False
            win.maximize()
            return True

        btn_max.connect("clicked", toggle_max)
        controls.append(btn_max)

        btn_close = Gtk.Button(label="x")
        btn_close.add_css_class("juno-win-btn")
        btn_close.connect("clicked", lambda _b: win.close())
        controls.append(btn_close)

        header.append(controls)
        handle.set_child(header)
        frame.append(handle)

        # WebKitGTK 6.0 Content Manager & preload shim
        content_manager = WebKit.UserContentManager()
        preload_src = build_preload_script(spec, is_compact=cfg.is_compact)
        user_script = WebKit.UserScript.new(
            preload_src,
            WebKit.UserContentInjectedFrames.TOP_FRAME,
            WebKit.UserScriptInjectionTime.START,
            None,
            None,
        )
        content_manager.add_script(user_script)

        webview = WebKit.WebView(user_content_manager=content_manager)
        webview.set_hexpand(True)
        webview.set_vexpand(True)

        settings = webview.get_settings()
        settings.set_enable_webgl(cfg.engines_3d_enabled)
        settings.set_enable_developer_extras(False)

        def eval_js(code: str) -> None:
            webview.evaluate_javascript(code, -1, None, None, None, None, None)

        def resolve_js(req_id: int, payload: dict[str, Any]) -> None:
            eval_js(f"window.__junoBridgeResolve({int(req_id)}, {json.dumps(payload)});")

        def on_script_message(_mgr: Any, value: Any) -> None:
            try:
                if hasattr(value, "get_js_value"):
                    value = value.get_js_value()
                raw = value.to_string() if value.is_string() else value.to_json(0)
                msg = json.loads(raw)
            except Exception:
                return
            req_id = int(msg.get("id", 0))
            method = str(msg.get("method", ""))
            args = msg.get("args", [])

            if method == "get_window_state":
                resolve_js(
                    req_id,
                    {
                        "mode": "desktop",
                        "frameless": True,
                        "maximized": bool(win.is_maximized()),
                        "tray_active": False,
                        "close_to_tray": False,
                        "title": title_lbl.get_text(),
                    },
                )
            elif method == "minimize":
                win.minimize()
                resolve_js(req_id, {"ok": True})
            elif method == "toggle_maximize":
                maximized = toggle_max()
                resolve_js(req_id, {"ok": True, "maximized": maximized})
            elif method == "set_title":
                new_title = str(args[0]) if args else spec.title
                win.set_title(new_title)
                title_lbl.set_text(new_title)
                resolve_js(req_id, {"ok": True})
            elif method in ("close", "quit_app", "hide_to_tray"):
                # Close ONLY this app window; keep shared loopback FastAPI daemon alive
                resolve_js(req_id, {"ok": True, "hidden": False})
                win.close()
            elif method == "set_close_to_tray":
                resolve_js(req_id, {"ok": True, "close_to_tray": False})
            elif method == "paste_to_previous_window":
                copied = copy_to_wayland_clipboard(str(args[0]) if args else "")
                resolve_js(req_id, {"ok": copied, "copied": copied, "pasted": False})
            elif method == "configure_cross_app_dictation":
                resolve_js(
                    req_id,
                    {
                        "ok": True,
                        "enabled": bool(args[0]) if args else False,
                        "registered": False,
                    },
                )
            else:
                resolve_js(req_id, {"ok": False})

        content_manager.connect("script-message-received::junoBridge", on_script_message)
        content_manager.register_script_message_handler("junoBridge")

        # Suspend 3D loops & audio whenever window loses focus or hides
        if cfg.suspend_3d_on_blur:
            def on_active_changed(w: Any, _pspec: Any) -> None:
                is_active = bool(w.is_active())
                eval_js(f"window.__junoSetWindowActive && window.__junoSetWindowActive({'true' if is_active else 'false'});")

            win.connect("notify::is-active", on_active_changed)

        if cfg.suspend_3d_on_hidden:
            def on_visible_changed(w: Any, _pspec: Any) -> None:
                if not w.is_visible():
                    eval_js("window.__junoSetWindowActive && window.__junoSetWindowActive(false);")

            win.connect("notify::visible", on_visible_changed)

        frame.append(webview)
        win.set_child(frame)
        webview.load_uri(f"{url.rstrip('/')}/")
        win.present()

    app.connect("activate", on_activate)
    return int(app.run([]))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 3 — Frameless Wayland Juno v2 App Launcher (GTK4 + WebKitGTK 6.0)"
    )
    parser.add_argument(
        "view",
        nargs="?",
        default="chat",
        help="Target Juno v2 view (chat, word, slides, gallery, piano, settings, workspace, ledger, storyboard, study, translator)",
    )
    parser.add_argument("--url", type=str, default=None, help="Override loopback daemon URL")
    parser.add_argument("--list-views", action="store_true", help="List supported app views")
    parser.add_argument("--check-deps", action="store_true", help="Verify GTK4 + WebKit 6.0 GI imports")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved launch config without opening a window")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list_views:
        for k, spec in APP_VIEWS.items():
            print(f"{k:<12} -> page={spec.page_id:<10} title={spec.title}")
        return 0

    if args.check_deps:
        import gi  # type: ignore[import-not-found]

        gi.require_version("Gtk", "4.0")
        gi.require_version("WebKit", "6.0")
        from gi.repository import Gtk, WebKit  # noqa: F401  # type: ignore[import-not-found]

        print("OK: GTK 4.0 + WebKitGTK 6.0 GI available")
        return 0

    key = args.view.strip().lower()
    if key not in APP_VIEWS:
        print(
            f"Unknown view '{args.view}'. Valid views: {', '.join(APP_VIEWS.keys())}",
            file=sys.stderr,
        )
        return 2

    spec = APP_VIEWS[key]
    cfg = load_bridge_config()
    url = resolve_daemon_url(cfg, args.url)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "mode": "dry-run",
                    "view": spec.view_id,
                    "page_id": spec.page_id,
                    "title": spec.title,
                    "window_size": [spec.width, spec.height],
                    "daemon_url": url,
                    "edition": cfg.effective_edition,
                    "hardware_profile": cfg.hardware_profile_name,
                    "engines_3d_enabled": cfg.engines_3d_enabled,
                    "theme": cfg.active_theme,
                    "clam_svg_exists": CLAM_PEARL_SVG_PATH.is_file(),
                },
                indent=2,
            )
        )
        return 0

    live_url = ensure_daemon_running(cfg, args.url)
    return launch_webkit_window(spec, cfg, live_url)


if __name__ == "__main__":
    raise SystemExit(main())
