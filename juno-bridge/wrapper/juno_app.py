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
import socket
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
    DEFAULT_SHELL_CONFIG_PATH,
    expand_path,
    load_bridge_config,
    read_shell_settings,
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
    "chat": AppViewSpec("chat", "chat", "Juno Chat", 1100, 680),
    "word": AppViewSpec("word", "word", "Juno Word", 1180, 690),
    "slides": AppViewSpec("slides", "slides", "Juno Slides", 1180, 690),
    "gallery": AppViewSpec("gallery", "gallery", "Juno Gallery", 1180, 690),
    "piano": AppViewSpec("piano", "piano", "Juno Piano Studio", 1180, 690),
    "settings": AppViewSpec("settings", "landing", "Juno Settings", 1100, 680, open_settings=True),
    "workspace": AppViewSpec("workspace", "workspace", "Juno Tasks & Gantt", 1180, 690),
    "ledger": AppViewSpec("ledger", "ledger", "Juno Ledger", 1180, 690),
    "storyboard": AppViewSpec(
        "storyboard", "word", "Juno Storyboard", 1180, 690, submode="storyboard"
    ),
    "study": AppViewSpec("study", "study", "Juno Study", 1100, 680),
    "translator": AppViewSpec("translator", "translator", "Juno Translator", 1100, 680),
    "home": AppViewSpec("home", "landing", "Juno Home", 1180, 690),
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
    hover = "rgba(16, 32, 51, 0.10)" if is_light else "rgba(255, 255, 255, 0.12)"
    capsule_bg = "rgba(244, 248, 253, 0.78)" if is_light else "rgba(10, 14, 28, 0.64)"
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
    border-radius: 14px;
}}
.juno-drag-strip {{
    background-color: transparent;
    min-width: 320px;
    min-height: 24px;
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
    min-width: 22px;
    min-height: 20px;
    padding: 1px 5px;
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


def _send_shell_ipc(cmd_line: str) -> bool:
    """Send a single-line window command to `$XDG_RUNTIME_DIR/juno-shell.sock`."""
    if not hasattr(socket, "AF_UNIX"):
        return False
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime or not Path(runtime).is_absolute():
        return False
    sock_file = Path(runtime) / "juno-shell.sock"
    if not sock_file.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.6)
            s.connect(str(sock_file))
            s.sendall((cmd_line.strip() + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


def _source_hardware_profile_env() -> None:
    """Populate `JUNO_HARDWARE_PROFILE` from runtime or `/etc/juno/hardware-profile.env` if unset."""
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    rt = os.environ.get("XDG_RUNTIME_DIR", "").strip() or f"/run/user/{uid}"
    for cand in (Path(rt) / "juno" / "hardware-profile.env", Path("/etc/juno/hardware-profile.env")):
        if cand.is_file():
            try:
                for line in cand.read_text(encoding="utf-8", errors="ignore").splitlines():
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k:
                        os.environ.setdefault(k, v)
            except OSError:
                pass
            break


def _detect_hybrid_intel_nvidia_gpu(drm_root: Path = Path("/sys/class/drm")) -> bool:
    override = os.environ.get("JUNO_HYBRID_GPU", "").strip().lower()
    if override in ("1", "true", "yes"):
        return True
    if override in ("0", "false", "no"):
        return False
    if not drm_root.is_dir():
        return False
    has_intel = False
    has_nvidia = False
    try:
        for entry in drm_root.iterdir():
            if not entry.name.startswith("card") or "-" in entry.name:
                continue
            vf = entry / "device" / "vendor"
            if not vf.is_file():
                continue
            v = vf.read_text(encoding="utf-8", errors="ignore").strip().lower()
            if v == "0x8086":
                has_intel = True
            elif v == "0x10de":
                has_nvidia = True
            if has_intel and has_nvidia:
                return True
    except OSError:
        return False
    return False


def launch_webkit_window(spec: AppViewSpec, cfg: BridgeRuntimeConfig, url: str) -> int:
    # Profile-aware GTK4 + WebKitGTK 6.0 Wayland renderer defaults (ngl replaces removed old gl)
    _source_hardware_profile_env()
    os.environ.setdefault("GTK_A11Y", "none")
    is_vbox = cfg.is_virtualbox or os.environ.get("JUNO_HARDWARE_PROFILE", "").strip().lower() == "virtualbox"
    is_hybrid = _detect_hybrid_intel_nvidia_gpu()
    if os.environ.get("GSK_RENDERER", "").strip().lower() == "gl":
        os.environ["GSK_RENDERER"] = "ngl"
    if is_vbox:
        os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
        os.environ.setdefault("GSK_RENDERER", "ngl")
        os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    else:
        os.environ.setdefault("GSK_RENDERER", "ngl")
        if is_hybrid:
            os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
        if cfg.is_compact:
            os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")

    import gi  # type: ignore[import-not-found]

    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, WebKit  # type: ignore[import-not-found]

    app = Gtk.Application(
        application_id="org.junoos.app",
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )
    closed_flag = {"v": False}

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

        title_state = {"current": spec.title}

        # Clean frameless overlay: Juno v2 owns its full edge-to-edge header (zero double titlebar!).
        # Only a minimal top-center Wayland drag strip + compact top-right monochrome (-, [], x) capsule float above.
        overlay = Gtk.Overlay()
        overlay.add_css_class("juno-app-frame")
        overlay.set_overflow(Gtk.Overflow.HIDDEN)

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

        my_pid_target = f"pid:{os.getpid()}"
        max_state = {"v": False}

        def minimize_to_tab(_btn: Any = None) -> None:
            if not _send_shell_ipc(f"minimize-window {my_pid_target}"):
                win.minimize()

        def toggle_max(_btn: Any = None) -> bool:
            if win.is_fullscreen():
                win.unfullscreen()
                return False
            if _send_shell_ipc(f"toggle-maximize {my_pid_target}"):
                max_state["v"] = not max_state["v"]
                return max_state["v"]
            if win.is_maximized():
                win.unmaximize()
                max_state["v"] = False
                return False
            win.maximize()
            max_state["v"] = True
            return True

        def toggle_fullscreen() -> None:
            if win.is_fullscreen():
                win.unfullscreen()
            else:
                win.fullscreen()

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def _on_key_pressed(_ctrl: Any, keyval: int, _keycode: int, _state: Any) -> bool:
            if keyval == getattr(Gdk, "KEY_F11", 0xFFC8):
                toggle_fullscreen()
                return True
            return False

        key_ctrl.connect("key-pressed", _on_key_pressed)
        win.add_controller(key_ctrl)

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
                        "maximized": bool(max_state["v"] or win.is_maximized()),
                        "tray_active": False,
                        "close_to_tray": False,
                        "title": title_state["current"],
                    },
                )
            elif method == "minimize":
                minimize_to_tab()
                resolve_js(req_id, {"ok": True})
            elif method == "toggle_maximize":
                maximized = toggle_max()
                resolve_js(req_id, {"ok": True, "maximized": maximized})
            elif method == "set_title":
                new_title = str(args[0]) if args else spec.title
                title_state["current"] = new_title
                win.set_title(new_title)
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

        overlay.set_child(webview)

        # Unobtrusive top-center Wayland drag handle (no visual header strip; double-click toggles maximize)
        drag_handle = Gtk.WindowHandle()
        drag_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        drag_strip.add_css_class("juno-drag-strip")
        dbl_click = Gtk.GestureClick()
        dbl_click.set_button(1)
        dbl_click.connect(
            "pressed",
            lambda _g, n_press, _x, _y: toggle_max() if n_press == 2 else None,
        )
        drag_strip.add_controller(dbl_click)
        drag_handle.set_child(drag_strip)
        drag_handle.set_halign(Gtk.Align.CENTER)
        drag_handle.set_valign(Gtk.Align.START)
        overlay.add_overlay(drag_handle)

        # Compact floating top-right monochrome flat glass controls (−, □, ×)
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        controls.add_css_class("juno-win-controls")
        controls.set_halign(Gtk.Align.END)
        controls.set_valign(Gtk.Align.START)
        controls.set_margin_top(7)
        controls.set_margin_end(10)

        btn_min = Gtk.Button(label="\u2212")
        btn_min.add_css_class("juno-win-btn")
        btn_min.set_tooltip_text("Minimize")
        btn_min.connect("clicked", minimize_to_tab)
        controls.append(btn_min)

        btn_max = Gtk.Button(label="\u25a1")
        btn_max.add_css_class("juno-win-btn")
        btn_max.set_tooltip_text("Maximize / Restore (F11 Fullscreen)")
        btn_max.connect("clicked", toggle_max)
        controls.append(btn_max)

        btn_close = Gtk.Button(label="\u00d7")
        btn_close.add_css_class("juno-win-btn")
        btn_close.set_tooltip_text("Close")
        btn_close.connect("clicked", lambda _b: win.close())
        controls.append(btn_close)

        overlay.add_overlay(controls)

        win.set_child(overlay)
        webview.load_uri(f"{url.rstrip('/')}/")
        win.present()

        # Live theme watcher (~1.5s mtime poll on ~/.config/juno/shell.toml)
        shell_p = expand_path(DEFAULT_SHELL_CONFIG_PATH)
        last_theme_state = {
            "mtime": shell_p.stat().st_mtime if shell_p.is_file() else 0.0,
            "theme": cfg.active_theme,
        }

        def _watch_shell_theme() -> bool:
            if closed_flag["v"]:
                return False
            cur_m = shell_p.stat().st_mtime if shell_p.is_file() else 0.0
            if cur_m != last_theme_state["mtime"]:
                last_theme_state["mtime"] = cur_m
                fresh_theme, _ = read_shell_settings(shell_p)
                if fresh_theme != last_theme_state["theme"]:
                    last_theme_state["theme"] = fresh_theme
                    provider.load_from_string(build_window_css(fresh_theme))
            return True

        GLib.timeout_add(1500, _watch_shell_theme)

    def on_shutdown(_gtk_app: Any) -> None:
        closed_flag["v"] = True

    app.connect("activate", on_activate)
    app.connect("shutdown", on_shutdown)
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
