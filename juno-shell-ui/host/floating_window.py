"""Juno OS 1.0 Phase 4 — Shared Frameless Floating Wayland Window Chrome (GTK4 + WebKitGTK 6.0).

Provides a native draggable `Gtk.WindowHandle` Liquid Glass titlebar (`0.8px` hairline border,
monochrome flat `-`, `[]`, `x` window controls — zero macOS traffic lights), live theme syncing
from `~/.config/juno/shell.toml` across all 10 official Juno themes, and profile-aware GTK4 /
WebKitGTK 6.0 renderer defaults shared with `juno_shell_ui.py`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any, Callable

from host.config import (
    DEFAULT_APP_THEMES_TOML,
    DEFAULT_SHELL_TOML,
    apply_renderer_env_defaults,
    expand_path,
    load_shell_state,
    resolve_app_theme,
)
from host.game_mode import is_game_mode_active
from host.ipc import send_command
from host.system_bridge import read_system_telemetry

# Canonical 10 official Juno themes — 1-to-1 hex parity with vendor/juno_v2/frontend/src/lib/themes.ts
CHROME_THEMES: dict[str, dict[str, Any]] = {
    "paul": {
        "light": False,
        "bg": "#0a1329",
        "header": "rgba(15, 35, 66, 0.96)",
        "border": "rgba(185, 211, 238, 0.18)",
        "border_soft": "rgba(185, 211, 238, 0.12)",
        "text": "#e8f0fb",
        "muted": "#9fb9d8",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(11, 114, 168, 0.24)",
        "badge_fg": "#b9d3ee",
        "rgba": (0.039, 0.075, 0.161, 1.0),
    },
    "warm": {
        "light": False,
        "bg": "#151236",
        "header": "rgba(34, 28, 90, 0.96)",
        "border": "rgba(248, 178, 85, 0.20)",
        "border_soft": "rgba(248, 178, 85, 0.12)",
        "text": "#fff1de",
        "muted": "#d6bccb",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(201, 69, 59, 0.24)",
        "badge_fg": "#f8b255",
        "rgba": (0.082, 0.071, 0.212, 1.0),
    },
    "golden": {
        "light": False,
        "bg": "#070a47",
        "header": "rgba(16, 20, 110, 0.96)",
        "border": "rgba(247, 186, 37, 0.20)",
        "border_soft": "rgba(247, 186, 37, 0.12)",
        "text": "#fff0c2",
        "muted": "#dccb92",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(232, 161, 23, 0.24)",
        "badge_fg": "#f7ba25",
        "rgba": (0.027, 0.039, 0.278, 1.0),
    },
    "far": {
        "light": False,
        "bg": "#12101c",
        "header": "rgba(29, 27, 51, 0.96)",
        "border": "rgba(242, 176, 78, 0.18)",
        "border_soft": "rgba(242, 176, 78, 0.11)",
        "text": "#e9e6f5",
        "muted": "#aaa7c9",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(74, 92, 192, 0.24)",
        "badge_fg": "#f2b04e",
        "rgba": (0.071, 0.063, 0.110, 1.0),
    },
    "cool": {
        "light": False,
        "bg": "#0e1030",
        "header": "rgba(24, 27, 74, 0.96)",
        "border": "rgba(182, 192, 255, 0.18)",
        "border_soft": "rgba(182, 192, 255, 0.11)",
        "text": "#e9ecff",
        "muted": "#aeb4e8",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(90, 95, 214, 0.24)",
        "badge_fg": "#b6c0ff",
        "rgba": (0.055, 0.063, 0.188, 1.0),
    },
    "sill": {
        "light": True,
        "bg": "#eef4fa",
        "header": "rgba(246, 250, 255, 0.97)",
        "border": "rgba(16, 32, 51, 0.18)",
        "border_soft": "rgba(16, 32, 51, 0.11)",
        "text": "#102033",
        "muted": "#293d54",
        "hover": "rgba(16, 32, 51, 0.08)",
        "badge_bg": "rgba(29, 90, 148, 0.12)",
        "badge_fg": "#0f3f6c",
        "rgba": (0.933, 0.957, 0.980, 1.0),
    },
    "paris": {
        "light": False,
        "bg": "#070c17",
        "header": "rgba(19, 35, 59, 0.96)",
        "border": "rgba(130, 204, 252, 0.18)",
        "border_soft": "rgba(130, 204, 252, 0.11)",
        "text": "#e8f2fc",
        "muted": "#94afd0",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(40, 106, 164, 0.24)",
        "badge_fg": "#82ccfc",
        "rgba": (0.027, 0.047, 0.090, 1.0),
    },
    "mirage": {
        "light": False,
        "bg": "#0b0b0d",
        "header": "rgba(23, 23, 26, 0.97)",
        "border": "rgba(228, 228, 223, 0.17)",
        "border_soft": "rgba(228, 228, 223, 0.11)",
        "text": "#f0f0ed",
        "muted": "#9e9ea6",
        "hover": "rgba(255, 255, 255, 0.09)",
        "badge_bg": "rgba(216, 216, 210, 0.18)",
        "badge_fg": "#e4e4df",
        "rgba": (0.043, 0.043, 0.051, 1.0),
    },
    "lantern": {
        "light": False,
        "bg": "#110a06",
        "header": "rgba(33, 21, 14, 0.97)",
        "border": "rgba(217, 136, 61, 0.20)",
        "border_soft": "rgba(217, 136, 61, 0.12)",
        "text": "#f2e3ce",
        "muted": "#bfa082",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(168, 66, 23, 0.26)",
        "badge_fg": "#d9883d",
        "rgba": (0.067, 0.039, 0.024, 1.0),
    },
    "cherry": {
        "light": False,
        "bg": "#1a0c13",
        "header": "rgba(45, 21, 33, 0.97)",
        "border": "rgba(255, 186, 140, 0.18)",
        "border_soft": "rgba(255, 186, 140, 0.11)",
        "text": "#fff0eb",
        "muted": "#e0b0b8",
        "hover": "rgba(255, 255, 255, 0.10)",
        "badge_bg": "rgba(176, 61, 89, 0.25)",
        "badge_fg": "#ffba8c",
        "rgba": (0.102, 0.047, 0.075, 1.0),
    },
}


# Smoked-dark Terminal chrome overrides (exact prototype `rgba(18, 28, 44, 0.90)` -> `#121c2c` on Window Sill)
TERMINAL_CHROME_THEMES: dict[str, dict[str, Any]] = {
    "sill": {
        "bg": "#121c2c",
        "header": "#121c2c",
        "border": "rgba(255, 255, 255, 0.16)",
        "text": "rgba(226, 236, 255, 0.65)",
        "muted": "rgba(226, 236, 255, 0.50)",
        "pill_bg": "rgba(255, 255, 255, 0.04)",
        "hover": "rgba(255, 255, 255, 0.12)",
        "rgba": (0.071, 0.110, 0.173, 1.0),
    },
}


def build_window_chrome_css(theme_key: str, variant: str = "default") -> str:
    """Return GTK4 CSS for a flat razor-thin 0.8px Liquid Glass floating window."""
    if variant == "terminal":
        base = CHROME_THEMES.get(theme_key, CHROME_THEMES["cool"])
        t = TERMINAL_CHROME_THEMES.get(
            theme_key,
            {
                "bg": base["bg"],
                "header": base["bg"],
                "border": base["border"],
                "text": base["muted"],
                "muted": base["muted"],
                "pill_bg": "rgba(255, 255, 255, 0.04)",
                "hover": base["hover"],
                "rgba": base["rgba"],
            },
        )
        return f"""
window, window.background {{
    background: transparent;
    background-color: rgba(0, 0, 0, 0);
    box-shadow: none;
    border: none;
}}
.juno-win-frame {{
    background-color: {t['bg']};
    border: 1px solid {t['border']};
    border-radius: 14px;
}}
.juno-win-header {{
    background-color: {t['header']};
    border-bottom: none;
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
    padding: 8px 16px 0 16px;
    min-height: 34px;
}}
.juno-win-title {{
    color: {t['text']};
    font-size: 10.5px;
    font-weight: 500;
    letter-spacing: 0.04em;
}}
.juno-win-controls {{
    background-color: {t['pill_bg']};
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 999px;
    padding: 2px 4px;
}}
button.juno-win-btn {{
    min-width: 22px;
    min-height: 20px;
    padding: 0 4px;
    border-radius: 999px;
    border: none;
    background: transparent;
    color: {t['muted']};
    font-size: 11px;
    font-weight: 500;
    box-shadow: none;
    transition: background-color 150ms ease, color 150ms ease;
}}
button.juno-win-btn:hover {{
    background-color: {t['hover']};
    color: #eef3ff;
}}
"""

    t = CHROME_THEMES.get(theme_key, CHROME_THEMES["sill"])
    return f"""
window, window.background {{
    background: transparent;
    background-color: rgba(0, 0, 0, 0);
    box-shadow: none;
    border: none;
}}
.juno-win-frame {{
    background-color: {t['bg']};
    border: 1px solid {t['border']};
    border-radius: 14px;
}}
.juno-win-header {{
    background-color: {t['header']};
    border-bottom: 1px solid {t['border_soft']};
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
    padding: 5px 10px 5px 14px;
    min-height: 36px;
}}
.juno-win-glyph {{
    color: {t['muted']};
    font-family: "JetBrains Mono", "Inter", monospace;
    font-size: 12px;
    font-weight: 600;
}}
.juno-win-title {{
    color: {t['text']};
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.02em;
}}
.juno-win-badge {{
    background-color: {t['badge_bg']};
    color: {t['badge_fg']};
    border: 1px solid {t['border_soft']};
    border-radius: 999px;
    padding: 1px 9px;
    font-family: "JetBrains Mono", monospace;
    font-size: 10.5px;
}}
.juno-win-controls {{
    background-color: transparent;
    border: 1px solid {t['border_soft']};
    border-radius: 999px;
    padding: 1px 4px;
}}
button.juno-win-btn {{
    min-width: 24px;
    min-height: 22px;
    padding: 0 5px;
    border-radius: 999px;
    border: none;
    background: transparent;
    color: {t['muted']};
    font-size: 12px;
    font-weight: 500;
    box-shadow: none;
    transition: background-color 120ms ease, color 120ms ease;
}}
button.juno-win-btn:hover {{
    background-color: {t['hover']};
    color: {t['text']};
}}
"""


def configure_app_renderer_env() -> dict[str, str]:
    """Apply verified profile-aware GTK4/WebKitGTK 6.0 renderer defaults before importing GI."""
    st = load_shell_state()
    return apply_renderer_env_defaults(
        hw_profile=st.hardware_profile,
        effective_edition=st.edition,
    )


def disable_webkit_partial_damage(webkit_mod: Any, settings: Any) -> list[str]:
    disabled: list[str] = []
    settings_cls = getattr(webkit_mod, "Settings", None)
    if settings_cls is None or not hasattr(settings_cls, "get_all_features"):
        return disabled
    try:
        fl = settings_cls.get_all_features()
        count = fl.get_length() if hasattr(fl, "get_length") else len(fl)
        for idx in range(count):
            feat = fl.get(idx)
            ident = feat.get_identifier() if hasattr(feat, "get_identifier") else ""
            if ident in ("UseDamagingInformationForCompositing", "PropagateDamagingInformation"):
                settings.set_feature_enabled(feat, False)
                disabled.append(ident)
    except Exception:
        pass
    return disabled


def copy_clipboard_text(text: str) -> bool:
    """Copy text to Wayland clipboard via wl-copy (safe no-shell fallback)."""
    if not text:
        return False
    try:
        proc = subprocess.Popen(
            ["wl-copy"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.communicate(text.encode("utf-8"), timeout=1.5)
        return proc.returncode == 0
    except Exception:
        return False


def paste_clipboard_text() -> str:
    """Read text from Wayland clipboard via wl-paste."""
    try:
        res = subprocess.run(
            ["wl-paste", "--no-newline"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.decode("utf-8", errors="replace")
    except Exception:
        pass
    return ""


def check_floating_gi_deps() -> tuple[bool, str]:
    configure_app_renderer_env()
    try:
        import gi  # type: ignore[import-not-found]

        gi.require_version("Gtk", "4.0")
        gi.require_version("WebKit", "6.0")
        from gi.repository import Gtk, WebKit  # noqa: F401
        return True, "GTK 4.0 + WebKitGTK 6.0 GI OK"
    except Exception as exc:
        return False, f"GTK4 / WebKitGTK 6.0 GI check failed: {exc}"


def run_floating_webkit_app(
    *,
    app_id: str,
    title: str,
    glyph: str,
    html_file: Path,
    width: int,
    height: int,
    initial_badge: str = "",
    variant: str = "default",
    app_theme_key: str = "",
    on_js_message: Callable[[dict[str, Any], dict[str, Any]], None],
    on_ready: Callable[[dict[str, Any]], None] | None = None,
    on_shutdown: Callable[[dict[str, Any]], None] | None = None,
    on_theme_changed: Callable[[str, dict[str, Any]], None] | None = None,
) -> int:
    """Launch a frameless Wayland floating window hosting a WebKitGTK 6.0 Liquid Glass view."""
    configure_app_renderer_env()

    import gi  # type: ignore[import-not-found]

    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, WebKit  # type: ignore[import-not-found]

    app = Gtk.Application(
        application_id=app_id,
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )

    ctx: dict[str, Any] = {
        "state": load_shell_state(),
        "webview": None,
        "window": None,
        "badge_label": None,
        "provider": None,
        "ready": False,
        "closed": False,
    }

    def eval_js(script: str) -> None:
        wv = ctx.get("webview")
        if wv is None or ctx.get("closed"):
            return
        try:
            wv.evaluate_javascript(script, -1, None, None, None, None, None)
        except Exception:
            pass

    def set_badge(text: str) -> None:
        lbl = ctx.get("badge_label")
        if lbl is None:
            return
        clean = (text or "").strip()
        lbl.set_text(clean)
        lbl.set_visible(bool(clean))

    def _resolve_rgba(theme_key: str) -> tuple[float, float, float, float]:
        if variant == "terminal" and theme_key in TERMINAL_CHROME_THEMES:
            return TERMINAL_CHROME_THEMES[theme_key]["rgba"]
        return CHROME_THEMES.get(theme_key, CHROME_THEMES["sill"])["rgba"]

    def _effective_theme(st_obj: Any) -> str:
        if app_theme_key:
            return resolve_app_theme(app_theme_key, st_obj.theme)
        return st_obj.theme

    def apply_theme(theme_key: str) -> None:
        key = theme_key if theme_key in CHROME_THEMES else "sill"
        prov = ctx.get("provider")
        if prov is not None:
            prov.load_from_string(build_window_chrome_css(key, variant=variant))
        wv = ctx.get("webview")
        if wv is not None:
            r, g, b, a = _resolve_rgba(key)
            rgba = Gdk.RGBA()
            rgba.red, rgba.green, rgba.blue, rgba.alpha = r, g, b, a
            wv.set_background_color(rgba)
        if ctx.get("ready"):
            tel = read_system_telemetry()
            payload_obj = {
                "theme": key,
                "isCompact": bool(ctx["state"].is_compact),
                "isVirtualBox": bool(ctx["state"].is_virtualbox),
                "hardwareProfile": ctx["state"].hardware_profile,
                "uiSoundsEnabled": bool(ctx["state"].ui_sounds_enabled),
                "uiSoundVolume": int(ctx["state"].ui_sound_volume),
                "gameMode": bool(is_game_mode_active()),
                "systemMuted": bool(tel.get("muted", False)),
                "systemVolume": int(tel.get("volume", 72)),
            }
            payload = json.dumps(payload_obj)
            eval_js(
                f"window.__junoApplyAppTheme && window.__junoApplyAppTheme({payload});"
                f"window.JunoSounds && window.JunoSounds.syncFromPayload({payload});"
            )
        if on_theme_changed is not None:
            on_theme_changed(key, ctx)

    ctx["eval_js"] = eval_js
    ctx["set_badge"] = set_badge
    ctx["apply_theme"] = apply_theme
    ctx["GLib"] = GLib

    def on_activate(gtk_app: Any) -> None:
        st = ctx["state"]
        eff_theme = _effective_theme(st)
        provider = Gtk.CssProvider()
        provider.load_from_string(build_window_chrome_css(eff_theme, variant=variant))
        ctx["provider"] = provider
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        win = Gtk.ApplicationWindow(application=gtk_app)
        win.set_title(title)
        win.set_default_size(width, height)
        win.set_decorated(False)
        ctx["window"] = win

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        frame.add_css_class("juno-win-frame")
        frame.set_overflow(Gtk.Overflow.HIDDEN)

        # Native Wayland draggable headerbar via Gtk.WindowHandle
        handle = Gtk.WindowHandle()
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.add_css_class("juno-win-header")

        title_area = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_area.set_hexpand(True)

        if glyph:
            glyph_lbl = Gtk.Label(label=glyph)
            glyph_lbl.add_css_class("juno-win-glyph")
            title_area.append(glyph_lbl)

        title_lbl = Gtk.Label(label=title)
        title_lbl.add_css_class("juno-win-title")
        title_area.append(title_lbl)

        badge_lbl = Gtk.Label(label=initial_badge)
        badge_lbl.add_css_class("juno-win-badge")
        badge_lbl.set_ellipsize(3)  # Pango.EllipsizeMode.END
        badge_lbl.set_max_width_chars(38)
        badge_lbl.set_visible(bool(initial_badge))
        title_area.append(badge_lbl)
        ctx["badge_label"] = badge_lbl

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        spacer.set_hexpand(True)
        title_area.append(spacer)
        header.append(title_area)

        my_pid_target = f"pid:{os.getpid()}"

        def _minimize_to_tab(_b: Any = None) -> None:
            ok, _ = send_command(f"minimize-window {my_pid_target}")
            if not ok:
                win.minimize()

        def _toggle_max(_b: Any = None) -> None:
            if win.is_fullscreen():
                win.unfullscreen()
                return
            ok, _ = send_command(f"toggle-maximize {my_pid_target}")
            if not ok:
                if win.is_maximized():
                    win.unmaximize()
                else:
                    win.maximize()

        def _toggle_fullscreen() -> None:
            if win.is_fullscreen():
                win.unfullscreen()
            else:
                win.fullscreen()

        # Double-clicking the titlebar toggles maximize/restore without breaking WindowHandle drag
        dbl_click = Gtk.GestureClick()
        dbl_click.set_button(1)
        dbl_click.connect(
            "pressed",
            lambda _g, n_press, _x, _y: _toggle_max() if n_press == 2 else None,
        )
        title_area.add_controller(dbl_click)

        # F11 toggles true fullscreen covering the taskbar (matching Zen Browser)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def _on_key_pressed(_ctrl: Any, keyval: int, _keycode: int, _state: Any) -> bool:
            if keyval == getattr(Gdk, "KEY_F11", 0xFFC8):
                _toggle_fullscreen()
                return True
            return False

        key_ctrl.connect("key-pressed", _on_key_pressed)
        win.add_controller(key_ctrl)

        # Monochrome flat Liquid Glass controls (-, [], x — zero macOS traffic lights)
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        controls.add_css_class("juno-win-controls")

        btn_min = Gtk.Button(label="\u2212")
        btn_min.add_css_class("juno-win-btn")
        btn_min.set_tooltip_text("Minimize")
        btn_min.connect("clicked", _minimize_to_tab)
        controls.append(btn_min)

        btn_max = Gtk.Button(label="\u25a1")
        btn_max.add_css_class("juno-win-btn")
        btn_max.set_tooltip_text("Maximize / Restore (F11 Fullscreen)")
        btn_max.connect("clicked", _toggle_max)
        controls.append(btn_max)

        btn_close = Gtk.Button(label="\u00d7")
        btn_close.add_css_class("juno-win-btn")
        btn_close.set_tooltip_text("Close")
        btn_close.connect("clicked", lambda _b: win.close())
        controls.append(btn_close)

        header.append(controls)
        handle.set_child(header)
        frame.append(handle)

        # WebKitGTK 6.0 Content View
        cm = WebKit.UserContentManager()

        def _handle_msg(_manager: Any, js_val: Any) -> None:
            try:
                raw = js_val.to_string() if hasattr(js_val, "to_string") else str(js_val)
                data = json.loads(raw)
            except Exception:
                return
            if not isinstance(data, dict):
                return
            action = str(data.get("action", "")).strip()
            if action == "ready":
                ctx["ready"] = True
                apply_theme(_effective_theme(ctx["state"]))
                if on_ready is not None:
                    on_ready(ctx)
                return
            if action == "close":
                win.close()
                return
            if action == "minimize":
                _minimize_to_tab()
                return
            if action == "maximize":
                _toggle_max()
                return
            if action == "fullscreen":
                _toggle_fullscreen()
                return
            if action == "copyClipboard":
                copy_clipboard_text(str(data.get("text", "")))
                return
            if action == "requestPaste":
                pasted = paste_clipboard_text()
                eval_js(
                    f"window.__junoOnClipboardPaste && window.__junoOnClipboardPaste({json.dumps(pasted)});"
                )
                return
            on_js_message(data, ctx)

        cm.connect("script-message-received::junoApp", _handle_msg)
        cm.register_script_message_handler("junoApp")

        wv = WebKit.WebView(user_content_manager=cm)
        wv.set_hexpand(True)
        wv.set_vexpand(True)
        wv.connect("context-menu", lambda *_args: True)

        r, g, b, a = _resolve_rgba(eff_theme)
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = r, g, b, a
        wv.set_background_color(rgba)

        settings = wv.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_allow_file_access_from_file_urls(True)
        settings.set_enable_webgl(False)
        if hasattr(settings, "set_media_playback_requires_user_gesture"):
            settings.set_media_playback_requires_user_gesture(False)
        disable_webkit_partial_damage(WebKit, settings)

        ctx["webview"] = wv
        wv.load_uri(html_file.resolve().as_uri())
        frame.append(wv)

        win.set_child(frame)
        win.present()

        # Live theme & UI sound watcher (~1.5s mtime poll on shell.toml, app-themes.toml, Game Mode)
        shell_p = expand_path(DEFAULT_SHELL_TOML)
        app_themes_p = expand_path(DEFAULT_APP_THEMES_TOML)
        last_state = {
            "mtime": shell_p.stat().st_mtime if shell_p.is_file() else 0.0,
            "at_mtime": app_themes_p.stat().st_mtime if app_themes_p.is_file() else 0.0,
            "theme": eff_theme,
            "sound_sig": (
                bool(ctx["state"].ui_sounds_enabled),
                int(ctx["state"].ui_sound_volume),
                bool(is_game_mode_active()),
            ),
            "ticks": 0,
        }

        def _watch_theme() -> bool:
            if ctx.get("closed"):
                return False
            last_state["ticks"] = int(last_state["ticks"]) + 1
            cur_m = shell_p.stat().st_mtime if shell_p.is_file() else 0.0
            cur_at = app_themes_p.stat().st_mtime if app_themes_p.is_file() else 0.0
            cur_gm = bool(is_game_mode_active())
            shell_changed = cur_m != last_state["mtime"] or cur_at != last_state["at_mtime"]
            if shell_changed:
                last_state["mtime"] = cur_m
                last_state["at_mtime"] = cur_at
                fresh = load_shell_state()
                ctx["state"] = fresh
                fresh_eff = _effective_theme(fresh)
                if fresh_eff != last_state["theme"]:
                    last_state["theme"] = fresh_eff
                    apply_theme(fresh_eff)
            cur_sig = (
                bool(ctx["state"].ui_sounds_enabled),
                int(ctx["state"].ui_sound_volume),
                cur_gm,
            )
            # Sync sound/mute state on shell.toml change, Game Mode change, or periodic ~6s telemetry refresh
            if shell_changed or cur_sig != last_state["sound_sig"] or (last_state["ticks"] % 4 == 0):
                last_state["sound_sig"] = cur_sig
                if ctx.get("ready"):
                    tel = read_system_telemetry()
                    snd_payload = json.dumps(
                        {
                            "uiSoundsEnabled": cur_sig[0],
                            "uiSoundVolume": cur_sig[1],
                            "gameMode": cur_sig[2],
                            "systemMuted": bool(tel.get("muted", False)),
                            "systemVolume": int(tel.get("volume", 72)),
                        }
                    )
                    eval_js(
                        f"window.JunoSounds && window.JunoSounds.syncFromPayload({snd_payload});"
                    )
            return True

        GLib.timeout_add(1500, _watch_theme)

    def _on_shutdown(_gtk_app: Any) -> None:
        ctx["closed"] = True
        if on_shutdown is not None:
            on_shutdown(ctx)

    app.connect("activate", on_activate)
    app.connect("shutdown", _on_shutdown)
    return int(app.run([]))
