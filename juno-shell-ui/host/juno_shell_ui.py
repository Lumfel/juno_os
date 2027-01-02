#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Transparent `gtk4-layer-shell` + WebKitGTK 6.0 Shell Daemon.

Hosts 4 lightweight transparent Wayland layer-shell WebViews:
1. Desktop (`Layer::Background`)  -> `web/desktop.html`
2. Floating Pill Dock (`Layer::Top`) -> `web/dock.html`
3. Right-Side Golden Ratio Control Panel (`Layer::Overlay`) -> `web/control-panel.html`
4. Spotlight Search (`Layer::Overlay`) -> `web/spotlight.html`

Listens on the exact same Unix socket (`$XDG_RUNTIME_DIR/juno-shell.sock`) as Rust
`juno-shell`, so `niri`'s `Super_L { spawn "juno-shell" "--toggle-panel"; }` and
`juno-bridge` theme reload work seamlessly without breaking Phase 1–3 binaries.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
LOG_FILE = Path("/tmp/juno-shell-ui.log")


def _log_startup(msg: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] [juno-shell-ui] {msg}"
    print(line, file=sys.stderr, flush=True)
    if sys.platform.startswith("linux"):
        try:
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))
_BRIDGE_ROOT = UI_ROOT.parent / "juno-bridge"
if _BRIDGE_ROOT.is_dir() and str(_BRIDGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_ROOT))

try:
    from daemon import hardware_api as _hw_api  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    _hw_api = None

from host.alarms import (  # noqa: E402
    check_due_alarms,
    create_alarm,
    delete_alarm,
    dismiss_alarm,
    load_alarms,
    save_alarms,
    snooze_alarm,
    toggle_alarm,
)
from host.background import (  # noqa: E402
    JUNO_MEDIA_SCHEME,
    advance_slideshow,
    apply_background_patch,
    apply_picked_background_path,
    background_to_frontend,
    list_media_dir,
    load_background_config,
    resolve_juno_media_uri,
    save_background_config,
)
from host.config import (  # noqa: E402
    DEFAULT_BOOT_TOML,
    DEFAULT_SHELL_TOML,
    ShellState,
    apply_renderer_env_defaults,
    expand_path,
    load_app_theme_overrides,
    load_clock_widget_config,
    load_shell_state,
    save_app_theme_overrides,
    save_clock_widget_config,
    save_shell_updates,
    sync_zen_theme_async,
)
from host.ipc import IpcServer, is_daemon_running, send_command, socket_path  # noqa: E402
from host.game_mode import (  # noqa: E402
    enter_game_mode,
    exit_game_mode,
    is_game_mode_active,
    recover_stale_game_mode,
)
from host.juno_update import check_for_updates, get_update_status  # noqa: E402
from host.niri_windows import (  # noqa: E402
    close_niri_window,
    focus_niri_window,
    focus_or_raise_niri_window,
    minimize_niri_window,
    query_niri_windows,
    resolve_niri_binary,
    restore_niri_window,
    toggle_maximize_niri_window,
)
from host.optics import (  # noqa: E402
    build_default_optical_payload,
    sanitize_optical_payload,
)
from host.pty_backend import load_guide_commands  # noqa: E402
from host.system_bridge import (  # noqa: E402
    execute_lock_power_action,
    launch_app,
    open_user_path,
    play_alert_chime,
    read_system_telemetry,
    reboot_system,
    run_juno_update_apply,
    run_terminal_command,
    scan_quick_files,
    set_bluetooth,
    set_brightness,
    set_night_light,
    set_power_profile,
    set_volume,
    set_wifi,
    shutdown_system,
    suspend_system,
    sync_session_activation_env,
    toggle_mute,
    trigger_screenshot,
    validate_update_channel,
)


def configure_vm_env_before_gtk() -> dict[str, str]:
    """Apply profile-aware GTK4 + WebKitGTK 6.0 Wayland renderer defaults before importing GI."""
    st = load_shell_state()
    return apply_renderer_env_defaults(
        hw_profile=st.hardware_profile,
        effective_edition=st.edition,
    )


def _disable_webkit_partial_damage(webkit_mod: Any, settings: Any) -> list[str]:
    """Disable WebKitGTK 6.0 partial-damage compositing flags on transparent overlay WebViews.

    Prevents alpha-0 swapchain smearing/wipes on bare-metal GPUs (e.g., HP Victus RTX 4050)
    while preserving full 60fps hardware-composited CSS animations.
    """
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


def is_ipc_allowed_while_locked(action: str, locked: bool) -> bool:
    """While locked, reject every IPC command except `resume-desktop`, lock power, and Game Mode state sync."""
    if not locked:
        return True
    return action in (
        "resume-desktop",
        "lock-reboot",
        "lock-poweroff",
        "game-mode-enter",
        "game-mode-exit",
    )


def reconcile_shell_game_mode_state(
    set_game_mode_shell_fn: Any,
    *,
    active_check_fn: Any = is_game_mode_active,
) -> bool:
    """Synchronize shell Game Mode state (dock hidden, desktop FX pause, DND) from `juno-game-mode.json`."""
    active = bool(active_check_fn())
    set_game_mode_shell_fn(active)
    return active


def handle_lock_power_ipc(
    action: str,
    *,
    locked: bool,
    set_session_locked: Any = None,
    power_executor: Any = execute_lock_power_action,
) -> tuple[bool, str]:
    """Execute an allowlisted lock-screen power IPC action without unlocking or dismissing the session."""
    if not is_ipc_allowed_while_locked(action, locked):
        return False, f"IPC action rejected while locked: {action!r}"
    mapping = {
        "lock-reboot": "reboot",
        "lock-poweroff": "poweroff",
    }
    power_key = mapping.get(action)
    if power_key is None:
        return False, f"Unsupported lock power IPC action: {action!r}"
    # Deliberately never invokes set_session_locked(False) — zero lock bypass
    _ = set_session_locked
    return power_executor(power_key)


def check_gi_deps() -> tuple[bool, str]:
    configure_vm_env_before_gtk()
    try:
        import gi  # type: ignore[import-not-found]

        gi.require_version("Gtk", "4.0")
        gi.require_version("WebKit", "6.0")
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk, Gtk4LayerShell, WebKit  # noqa: F401
        return True, "GTK 4.0 + WebKitGTK 6.0 + Gtk4LayerShell 1.0 OK"
    except Exception as exc:
        return False, f"GI dependency check failed: {exc}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 4 — Transparent gtk4-layer-shell + WebKitGTK 6.0 Shell"
    )
    parser.add_argument("--daemon", action="store_true", help="Start shell daemon (default)")
    parser.add_argument("--toggle-panel", action="store_true", help="Toggle Control Panel via IPC")
    parser.add_argument("--show-panel", action="store_true", help="Show Control Panel via IPC")
    parser.add_argument("--hide-panel", action="store_true", help="Hide Control Panel via IPC")
    parser.add_argument("--toggle-search", action="store_true", help="Toggle Spotlight Search via IPC")
    parser.add_argument("--reload-config", action="store_true", help="Reload shell.toml/boot.toml via IPC")
    parser.add_argument(
        "--minimize-window",
        nargs="?",
        const="focused",
        default=None,
        metavar="TARGET",
        help="Minimize target window (id, pid:<pid>, or focused) to taskbar tab via IPC",
    )
    parser.add_argument(
        "--restore-window",
        nargs="?",
        const="focused",
        default=None,
        metavar="TARGET",
        help="Restore minimized target window via IPC",
    )
    parser.add_argument(
        "--toggle-maximize",
        nargs="?",
        const="focused",
        default=None,
        metavar="TARGET",
        help="Toggle maximize/restore on target window (id, pid:<pid>, or focused) via IPC",
    )
    parser.add_argument("--notify", nargs=2, metavar=("TITLE", "BODY"), help="Send desktop toast via IPC")
    parser.add_argument("--check-deps", action="store_true", help="Verify GTK4/WebKit6/LayerShell GI deps")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved config & web paths and exit")
    return parser.parse_args(argv)


def _apply_dock_geometry(win: Any, ls: Any, dock_edge: str) -> None:
    edge = (dock_edge or "bottom").strip().lower()
    if edge not in ("bottom", "top", "left", "right"):
        edge = "bottom"
    if ls is not None and ls.is_supported():
        ls.set_anchor(win, ls.Edge.TOP, edge == "top")
        ls.set_anchor(win, ls.Edge.BOTTOM, edge == "bottom")
        ls.set_anchor(win, ls.Edge.LEFT, edge == "left")
        ls.set_anchor(win, ls.Edge.RIGHT, edge == "right")
        ls.set_margin(win, ls.Edge.TOP, 8 if edge == "top" else 0)
        ls.set_margin(win, ls.Edge.BOTTOM, 8 if edge == "bottom" else 0)
        ls.set_margin(win, ls.Edge.LEFT, 8 if edge == "left" else 0)
        ls.set_margin(win, ls.Edge.RIGHT, 8 if edge == "right" else 0)
        # Tight 72px exclusive zone (8px edge margin + 64px surface) so transparent dock space
        # never overlaps or steals clicks from maximized application windows.
        ls.set_exclusive_zone(win, 72)
        if hasattr(ls, "set_keyboard_mode") and hasattr(ls, "KeyboardMode"):
            ls.set_keyboard_mode(win, ls.KeyboardMode.NONE)
    if edge in ("left", "right"):
        win.set_default_size(64, 620)
        win.set_size_request(64, 620)
    else:
        win.set_default_size(1140, 64)
        win.set_size_request(1140, 64)


def _apply_dock_game_mode_geometry(
    win: Any,
    ls: Any,
    dock_edge: str,
    *,
    game_mode: bool,
    revealed: bool,
) -> None:
    """Configure Dock layer-shell geometry during Game Mode (`exclusive_zone=0` hover-reveal handle).

    - Normal desktop (`game_mode=False`): standard 72px exclusive zone.
    - Game Mode collapsed (`game_mode=True, revealed=False`): `exclusive_zone=0`, compact `88x12`
      (or `12x88` vertical) edge strip at margin `0` hosting the subtle `36px x 4px` hover handle
      so fullscreen games cover the screen cleanly and never lose edge clicks outside the handle.
    - Game Mode hovered (`game_mode=True, revealed=True`): `exclusive_zone=0`, full dock pill size
      so the user can click `Game Mode · Exit` or any dock button without resizing the game window.
    """
    if not game_mode:
        _apply_dock_geometry(win, ls, dock_edge)
        return

    edge = (dock_edge or "bottom").strip().lower()
    if edge not in ("bottom", "top", "left", "right"):
        edge = "bottom"

    if ls is not None and ls.is_supported():
        ls.set_anchor(win, ls.Edge.TOP, edge == "top")
        ls.set_anchor(win, ls.Edge.BOTTOM, edge == "bottom")
        ls.set_anchor(win, ls.Edge.LEFT, edge == "left")
        ls.set_anchor(win, ls.Edge.RIGHT, edge == "right")
        margin_px = 8 if revealed else 0
        ls.set_margin(win, ls.Edge.TOP, margin_px if edge == "top" else 0)
        ls.set_margin(win, ls.Edge.BOTTOM, margin_px if edge == "bottom" else 0)
        ls.set_margin(win, ls.Edge.LEFT, margin_px if edge == "left" else 0)
        ls.set_margin(win, ls.Edge.RIGHT, margin_px if edge == "right" else 0)
        ls.set_exclusive_zone(win, 0)
        if hasattr(ls, "set_keyboard_mode") and hasattr(ls, "KeyboardMode"):
            kb_mode = ls.KeyboardMode.ON_DEMAND if revealed else ls.KeyboardMode.NONE
            ls.set_keyboard_mode(win, kb_mode)

    if revealed:
        if edge in ("left", "right"):
            win.set_default_size(64, 620)
            win.set_size_request(64, 620)
        else:
            win.set_default_size(1140, 64)
            win.set_size_request(1140, 64)
    else:
        if edge in ("left", "right"):
            win.set_default_size(12, 88)
            win.set_size_request(12, 88)
        else:
            win.set_default_size(88, 12)
            win.set_size_request(88, 12)


def _apply_apps_geometry(win: Any, ls: Any, dock_edge: str) -> None:
    edge = (dock_edge or "bottom").strip().lower()
    if edge not in ("bottom", "top", "left", "right"):
        edge = "bottom"
    if ls is not None and ls.is_supported():
        ls.set_anchor(win, ls.Edge.TOP, edge == "top")
        ls.set_anchor(win, ls.Edge.BOTTOM, edge == "bottom")
        ls.set_anchor(win, ls.Edge.LEFT, edge == "left")
        ls.set_anchor(win, ls.Edge.RIGHT, edge == "right")
        ls.set_margin(win, ls.Edge.TOP, 68 if edge == "top" else 0)
        ls.set_margin(win, ls.Edge.BOTTOM, 68 if edge == "bottom" else 0)
        ls.set_margin(win, ls.Edge.LEFT, 68 if edge == "left" else 0)
        ls.set_margin(win, ls.Edge.RIGHT, 68 if edge == "right" else 0)
        ls.set_exclusive_zone(win, 0)
    win.set_default_size(592, 422)
    win.set_size_request(592, 422)


def compute_panel_margins(orientation: str, dock_edge: str = "bottom") -> dict[str, int]:
    """Compute layer-shell margins so Control Panel never collides with any dock edge (`bottom`/`top`/`left`/`right`)."""
    mode = (orientation or "original").strip().lower()
    if mode not in ("original", "central", "top_center"):
        mode = "original"
    edge = (dock_edge or "bottom").strip().lower()
    if edge not in ("bottom", "top", "left", "right"):
        edge = "bottom"

    top_m = 84 if edge == "top" else 18
    bot_m = 84 if edge == "bottom" else 18
    right_m = 84 if edge == "right" else 18
    left_m = 84 if edge == "left" else 18

    if mode == "central":
        return {
            "top": top_m if edge == "top" else 0,
            "bottom": bot_m if edge == "bottom" else 0,
            "left": left_m if edge == "left" else 0,
            "right": right_m if edge == "right" else 0,
        }
    if mode == "top_center":
        return {"top": top_m, "bottom": 0, "left": 0, "right": 0}
    return {"top": top_m, "bottom": bot_m, "left": 0, "right": right_m}


def _apply_panel_geometry(
    win: Any,
    ls: Any,
    orientation: str,
    is_compact: bool,
    dock_edge: str = "bottom",
) -> None:
    mode = (orientation or "original").strip().lower()
    if mode not in ("original", "central", "top_center"):
        mode = "original"
    margins = compute_panel_margins(mode, dock_edge)
    if ls is not None and ls.is_supported():
        if mode == "central":
            ls.set_anchor(win, ls.Edge.RIGHT, False)
            ls.set_anchor(win, ls.Edge.LEFT, False)
            ls.set_anchor(win, ls.Edge.TOP, False)
            ls.set_anchor(win, ls.Edge.BOTTOM, False)
        elif mode == "top_center":
            ls.set_anchor(win, ls.Edge.RIGHT, False)
            ls.set_anchor(win, ls.Edge.LEFT, False)
            ls.set_anchor(win, ls.Edge.TOP, True)
            ls.set_anchor(win, ls.Edge.BOTTOM, False)
        else:
            # Right-side anchored Control Panel (RIGHT + TOP + BOTTOM)
            ls.set_anchor(win, ls.Edge.RIGHT, True)
            ls.set_anchor(win, ls.Edge.TOP, True)
            ls.set_anchor(win, ls.Edge.BOTTOM, True)
            ls.set_anchor(win, ls.Edge.LEFT, False)
        ls.set_margin(win, ls.Edge.TOP, margins["top"])
        ls.set_margin(win, ls.Edge.BOTTOM, margins["bottom"])
        ls.set_margin(win, ls.Edge.LEFT, margins["left"])
        ls.set_margin(win, ls.Edge.RIGHT, margins["right"])

    # Fixed steady height per orientation (#setScroll handles inner scrolling cleanly without
    # mid-transition zwlr_layer_surface_v1 buffer reallocation on Settings -> Themes; includes
    # 18px top / 22px side / 26px bottom transparent shadow gutter > 3*sigma so outer shadow never clips).
    if mode == "central":
        w, h = (500 if is_compact else 536), (520 if is_compact else 640)
        win.set_default_size(w, h)
        win.set_size_request(w, h)
    elif mode == "top_center":
        w, h = (472 if is_compact else 496), (500 if is_compact else 616)
        win.set_default_size(w, h)
        win.set_size_request(w, h)
    else:
        w, h = (436 if is_compact else 460), (560 if is_compact else 700)
        win.set_default_size(w, h)
        win.set_size_request(w, 460)


def run_shell_daemon() -> int:
    if is_daemon_running():
        print(
            f"[juno-shell-ui] Shell daemon already running on {socket_path()}; skipping duplicate launch.",
            file=sys.stderr,
        )
        return 0

    configure_vm_env_before_gtk()

    import gi  # type: ignore[import-not-found]

    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell  # type: ignore[import-not-found]
    except Exception:
        LayerShell = None

    from gi.repository import Gdk, Gio, GLib, Gtk, WebKit  # type: ignore[import-not-found]

    # Auto-recover any stale Game Mode state left behind by a SIGKILLed owner or power cut
    try:
        rec_info = recover_stale_game_mode()
        if rec_info.get("recovered"):
            _log_startup(
                f"recovered stale Game Mode state from dead owner_pid={rec_info.get('owner_pid')}"
            )
    except Exception as exc:
        _log_startup(f"game_mode startup recovery check skipped: {exc}")

    initial_state = load_shell_state()
    # Propagate profile-appropriate GTK4 renderer vars (VirtualBox `GSK_RENDERER=cairo` +
    # `LIBGL_ALWAYS_SOFTWARE=1` vs native `GSK_RENDERER=ngl`) to `systemd --user` + D-Bus and
    # restart `xdg-desktop-portal-gtk.service` on VirtualBox so Nautilus & portal dialogs render visibly.
    threading.Thread(
        target=sync_session_activation_env,
        args=(initial_state.hardware_profile,),
        daemon=True,
    ).start()
    initial_bg = load_background_config()
    if initial_bg.get("mode") == "slideshow" and initial_bg.get("slideshow_folder"):
        initial_bg, bg_changed = advance_slideshow(
            initial_bg, force=(not initial_bg.get("slideshow_current"))
        )
        if bg_changed:
            save_background_config(initial_bg)
    minimized_windows: dict[int, Any] = {}
    maximized_windows: dict[int, tuple[int, int]] = {}
    state_box: dict[str, Any] = {
        "state": initial_state,
        "background": initial_bg,
        "app_themes": load_app_theme_overrides(),
        "clock_widget": load_clock_widget_config(),
        "share_manager": _hw_api.EphemeralLanShareManager() if _hw_api is not None else None,
        "update_info": get_update_status(),
        "update_checking": False,
        "optics": build_default_optical_payload(
            initial_state.theme, wallpaper_mode=initial_state.wallpaper_mode
        ),
        "telemetry": read_system_telemetry(),
        "alarms": load_alarms(),
        "fired_alarms": set(),
        "minimized_windows": minimized_windows,
        "maximized_windows": maximized_windows,
        "windows_list": query_niri_windows(tracked_minimized=minimized_windows),
        "windows_sig": "",
        "jn_commands": load_guide_commands(),
        "quick_files": scan_quick_files(),
        "gtk_app": None,
        "views": {},
        "ready_views": set(),
        "pending_open": {},
        "pending_alarms": [],
        "overlay_was_active": {"panel": False, "search": False, "apps": False},
        "overlay_blur_src": {"panel": 0, "search": 0, "apps": 0},
        "panel_last_interaction_ts": 0.0,
        "windows": {},
        "panel_open": False,
        "panel_show_src": 0,
        "panel_hide_src": 0,
        "apps_open": False,
        "apps_show_src": 0,
        "apps_hide_src": 0,
        "search_open": False,
        "search_hide_src": 0,
        "locked": False,
        "modal_dialog_open": False,
        "game_mode": is_game_mode_active(),
        "game_mode_busy": False,
        "game_mode_op_lock": threading.Lock(),
        "dock_game_revealed": False,
        "dock_hidden": False,
        "dnd": False,
        "ipc": None,
    }

    ls_supported = bool(LayerShell is not None and LayerShell.is_supported())
    _log_startup(
        f"startup Gtk4LayerShell.is_supported()={ls_supported} "
        f"niri_bin={resolve_niri_binary()!r} "
        f"initial_windows={len(state_box['windows_list'])} "
        f"LD_PRELOAD={os.environ.get('LD_PRELOAD', '')!r} "
        f"GSK_RENDERER={os.environ.get('GSK_RENDERER', '')!r} "
        f"LIBGL_ALWAYS_SOFTWARE={os.environ.get('LIBGL_ALWAYS_SOFTWARE', '')!r} "
        f"WEBKIT_DISABLE_DMABUF_RENDERER={os.environ.get('WEBKIT_DISABLE_DMABUF_RENDERER', '')!r} "
        f"WEBKIT_DISABLE_COMPOSITING_MODE={os.environ.get('WEBKIT_DISABLE_COMPOSITING_MODE', '')!r} "
        f"profile={state_box['state'].hardware_profile} "
        f"edition={state_box['state'].edition} "
        f"theme={state_box['state'].theme}"
    )

    app = Gtk.Application(
        application_id="org.junoos.shell.ui",
        flags=Gio.ApplicationFlags.FLAGS_NONE,
    )

    def _register_juno_media_scheme() -> None:
        """Register CORS-enabled `juno-media://wallpaper/<path>` on the default WebContext.

        WebKitGTK 6.0 restricts `file://` documents under `juno-shell-ui/web/` from loading
        cross-directory `file:///home/<user>/Pictures/*.jpg` assets or reading pixels into
        `<canvas>` (`optCanvas.getImageData` / `toDataURL`). Serving validated regular image
        files over `juno-media://` guarantees reliable wallpaper rendering, Recent Images
        thumbnails, and untainted SDF glass refraction snapshots.
        """
        try:
            web_ctx = WebKit.WebContext.get_default()
        except Exception as exc:
            _log_startup(f"WebContext unavailable for {JUNO_MEDIA_SCHEME}: {exc}")
            return

        try:
            sec_mgr = web_ctx.get_security_manager()
            if sec_mgr is not None:
                if hasattr(sec_mgr, "register_uri_scheme_as_cors_enabled"):
                    sec_mgr.register_uri_scheme_as_cors_enabled(JUNO_MEDIA_SCHEME)
                if hasattr(sec_mgr, "register_uri_scheme_as_local"):
                    sec_mgr.register_uri_scheme_as_local(JUNO_MEDIA_SCHEME)
        except Exception as exc:
            _log_startup(f"security_manager registration warning: {exc}")

        def _handle_juno_media_request(req: Any, *_extra: Any) -> None:
            uri = ""
            try:
                uri = str(req.get_uri() or "")
                resolved = resolve_juno_media_uri(uri)
                if resolved is None:
                    err = GLib.Error.new_literal(
                        Gio.io_error_quark(),
                        "Blocked or missing wallpaper media path",
                        int(Gio.IOErrorEnum.NOT_FOUND),
                    )
                    req.finish_error(err)
                    return
                img_path, mime = resolved
                raw_bytes = img_path.read_bytes()
                gbytes = GLib.Bytes.new(raw_bytes)
                stream = Gio.MemoryInputStream.new_from_bytes(gbytes)
                if hasattr(WebKit, "URISchemeResponse") and hasattr(req, "finish_with_response"):
                    resp = WebKit.URISchemeResponse.new(stream, len(raw_bytes))
                    resp.set_status(200, "OK")
                    resp.set_content_type(mime)
                    try:
                        gi.require_version("Soup", "3.0")
                        from gi.repository import Soup  # type: ignore[import-not-found]

                        hdrs = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
                        hdrs.append("Access-Control-Allow-Origin", "*")
                        hdrs.append("Cache-Control", "no-cache")
                        resp.set_http_headers(hdrs)
                    except Exception:
                        pass
                    req.finish_with_response(resp)
                else:
                    req.finish(stream, len(raw_bytes), mime)
            except Exception as exc:
                _log_startup(f"juno-media load error for {uri!r}: {exc}")
                try:
                    err = GLib.Error.new_literal(
                        Gio.io_error_quark(),
                        str(exc),
                        int(Gio.IOErrorEnum.FAILED),
                    )
                    req.finish_error(err)
                except Exception:
                    pass

        try:
            web_ctx.register_uri_scheme(JUNO_MEDIA_SCHEME, _handle_juno_media_request)
        except Exception as exc:
            _log_startup(f"register_uri_scheme({JUNO_MEDIA_SCHEME}) warning: {exc}")

    _register_juno_media_scheme()

    def eval_view(name: str, js: str) -> None:
        wv = state_box["views"].get(name)
        if wv is not None:
            wv.evaluate_javascript(js, -1, None, None, None, None, None)

    def broadcast_state() -> None:
        payload = json.dumps(
            {
                "state": state_box["state"].to_frontend_dict(),
                "background": background_to_frontend(
                    state_box["background"], uri_scheme=JUNO_MEDIA_SCHEME
                ),
                "appThemes": state_box["app_themes"],
                "clockWidget": state_box["clock_widget"],
                "updateInfo": state_box["update_info"],
                "updateChecking": state_box["update_checking"],
                "optics": state_box["optics"],
                "telemetry": state_box["telemetry"],
                "alarms": state_box["alarms"],
                "windows": state_box["windows_list"],
                "jnCommands": state_box["jn_commands"],
                "quickFiles": state_box["quick_files"],
                "gameMode": state_box["game_mode"],
                "gameModeBusy": state_box["game_mode_busy"],
                "dnd": state_box["dnd"],
            }
        )
        js = f"window.__junoSyncState && window.__junoSyncState({payload});"
        for name in list(state_box["views"].keys()):
            eval_view(name, js)

    def broadcast_optics() -> None:
        payload = json.dumps(state_box["optics"])
        js = f"window.__junoSyncOptics && window.__junoSyncOptics({payload});"
        for name in ("dock", "panel", "search", "apps"):
            if name in state_box["views"]:
                eval_view(name, js)

    def _sync_desktop_clock_dim() -> None:
        dimmed = bool(state_box["apps_open"] or state_box["search_open"])
        eval_view(
            "desktop",
            f"window.__junoSetClockOverlayDim && window.__junoSetClockOverlayDim({json.dumps(dimmed)});",
        )

    def push_toast(title: str, body: str = "") -> None:
        if state_box["dnd"] or state_box["game_mode"]:
            return
        payload = json.dumps({"title": title, "body": body})
        eval_view("desktop", f"window.__junoToast && window.__junoToast({payload});")

    def _set_layer_kb_mode(win: Any, mode: Any) -> None:
        if win is not None and LayerShell is not None and LayerShell.is_supported():
            LayerShell.set_keyboard_mode(win, mode)

    def _cancel_overlay_blur_timer(name: str) -> None:
        src_id = state_box["overlay_blur_src"].get(name, 0)
        if src_id:
            GLib.source_remove(src_id)
            state_box["overlay_blur_src"][name] = 0

    def _wire_overlay_blur_dismiss(name: str, win: Any, hide_fn: Any) -> None:
        """Auto-dismiss floating overlays when focus moves to an app window.

        Suppresses transient Wayland/WebKit `is-active` blips during internal Command Panel
        dropdown/Settings interactions (`panel_last_interaction_ts`) and modal file dialogs.
        """
        def _on_active(w: Any, _pspec: Any) -> None:
            if w.is_active():
                _cancel_overlay_blur_timer(name)
                state_box["overlay_was_active"][name] = True
            elif state_box["overlay_was_active"].get(name) and w.is_visible():
                if name == "panel":
                    if state_box["modal_dialog_open"]:
                        _cancel_overlay_blur_timer(name)
                        return
                    if (time.monotonic() - state_box["panel_last_interaction_ts"]) < 0.9:
                        _cancel_overlay_blur_timer(name)
                        return
                _cancel_overlay_blur_timer(name)

                def _confirm_blur_dismiss() -> bool:
                    state_box["overlay_blur_src"][name] = 0
                    if name == "panel":
                        if state_box["modal_dialog_open"]:
                            return False
                        if (time.monotonic() - state_box["panel_last_interaction_ts"]) < 0.9:
                            return False
                    if (
                        not w.is_active()
                        and w.is_visible()
                        and state_box["overlay_was_active"].get(name)
                    ):
                        state_box["overlay_was_active"][name] = False
                        hide_fn()
                    return False

                state_box["overlay_blur_src"][name] = GLib.timeout_add(220, _confirm_blur_dismiss)

        win.connect("notify::is-active", _on_active)

    def open_background_picker(kind: str) -> None:
        """Open a GTK4 FileDialog (with in-process FileChooserNative fallback) without losing the panel."""
        pwin = state_box["windows"].get("panel")
        parent_win = pwin or state_box["windows"].get("desktop")
        if parent_win is None:
            push_toast("Background", "Shell window unavailable for file selection")
            return

        state_box["modal_dialog_open"] = True
        state_box["panel_last_interaction_ts"] = time.monotonic()
        _cancel_overlay_blur_timer("panel")

        # Temporarily drop panel_win from Layer.OVERLAY -> Layer.TOP (KeyboardMode.NONE) while the
        # picker is open so the xdg_toplevel file chooser maps IN FRONT OF the panel and takes focus
        # in niri rather than hiding behind an OVERLAY surface.
        if (
            pwin is not None
            and state_box["panel_open"]
            and LayerShell is not None
            and LayerShell.is_supported()
        ):
            try:
                LayerShell.set_layer(pwin, LayerShell.Layer.TOP)
                _set_layer_kb_mode(pwin, LayerShell.KeyboardMode.NONE)
            except Exception:
                pass

        pics_dir = Path.home() / "Pictures"
        init_dir = pics_dir if pics_dir.is_dir() else Path.home()

        def _make_image_filter() -> Any:
            img_filter = Gtk.FileFilter()
            img_filter.set_name("Images (PNG, JPEG, WebP)")
            for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.PNG", "*.JPG", "*.JPEG", "*.WEBP"):
                img_filter.add_pattern(pat)
            return img_filter

        def _commit_picked_path(chosen: str | None) -> None:
            if not chosen:
                return
            ok, saved, err = apply_picked_background_path(
                state_box["background"], kind, chosen
            )
            if not ok:
                push_toast("Background", err or "Could not apply selected path")
                return
            state_box["background"] = saved
            if kind != "folder" and saved.get("picture_path"):
                save_shell_updates(
                    {"wallpaperMode": "photo", "photoPath": saved["picture_path"]},
                    sync_bridge=False,
                    sync_zen=False,
                )
                state_box["state"] = load_shell_state()
            broadcast_state()

        def _release_modal() -> None:
            state_box["panel_last_interaction_ts"] = time.monotonic()
            pw = state_box["windows"].get("panel")
            if pw is not None and state_box["panel_open"]:
                if LayerShell is not None and LayerShell.is_supported():
                    try:
                        LayerShell.set_layer(pw, LayerShell.Layer.OVERLAY)
                        _set_layer_kb_mode(pw, LayerShell.KeyboardMode.ON_DEMAND)
                    except Exception:
                        pass
                pw.set_visible(True)
                pw.present()

            def _clear_flag() -> bool:
                state_box["modal_dialog_open"] = False
                return False

            GLib.timeout_add(320, _clear_flag)

        def _is_user_cancel(exc: Exception) -> bool:
            msg_low = str(exc).lower()
            return any(tok in msg_low for tok in ("dismissed", "cancelled", "canceled"))

        def _open_fallback_chooser() -> bool:
            if not hasattr(Gtk, "FileChooserNative"):
                return False
            try:
                act = (
                    Gtk.FileChooserAction.SELECT_FOLDER
                    if kind == "folder"
                    else Gtk.FileChooserAction.OPEN
                )
                title = (
                    "Choose a Slideshow Folder"
                    if kind == "folder"
                    else "Choose a Background Photo"
                )
                chooser = Gtk.FileChooserNative.new(title, parent_win, act, "Select", "Cancel")
                chooser.set_modal(True)
                try:
                    chooser.set_current_folder(Gio.File.new_for_path(str(init_dir)))
                except Exception:
                    pass
                if kind != "folder":
                    try:
                        chooser.add_filter(_make_image_filter())
                    except Exception:
                        pass
                # Keep strong ref on state_box until response fires so GC never drops native dialog
                state_box["_active_file_chooser"] = chooser

                def _on_native_resp(dlg: Any, resp_id: Any) -> None:
                    state_box.pop("_active_file_chooser", None)
                    try:
                        if resp_id == Gtk.ResponseType.ACCEPT:
                            gf = dlg.get_file()
                            _commit_picked_path(gf.get_path() if gf is not None else None)
                    except Exception as nexc:
                        _log_startup(f"fallback FileChooserNative error: {nexc}")
                    finally:
                        try:
                            dlg.destroy()
                        except Exception:
                            pass
                        _release_modal()

                chooser.connect("response", _on_native_resp)
                chooser.show()
                return True
            except Exception as fexc:
                _log_startup(f"fallback FileChooserNative launch failed: {fexc}")
                return False

        if not hasattr(Gtk, "FileDialog"):
            if not _open_fallback_chooser():
                _release_modal()
                push_toast("Background", "Native GTK4 FileDialog unavailable in this session")
            return

        dialog = Gtk.FileDialog()
        dialog.set_modal(True)
        try:
            dialog.set_initial_folder(Gio.File.new_for_path(str(init_dir)))
        except Exception:
            pass

        if kind == "folder":
            dialog.set_title("Choose a Slideshow Folder")

            def _on_folder_done(dlg: Any, res: Any) -> None:
                used_fallback = False
                try:
                    gfile = dlg.select_folder_finish(res)
                    chosen = gfile.get_path() if gfile is not None else None
                    _commit_picked_path(chosen)
                except Exception as exc:
                    if not _is_user_cancel(exc):
                        _log_startup(f"FileDialog.select_folder failed ({exc}); trying fallback")
                        used_fallback = _open_fallback_chooser()
                        if not used_fallback:
                            push_toast("Background", f"Folder picker failed: {exc}")
                finally:
                    if not used_fallback:
                        _release_modal()

            dialog.select_folder(parent_win, None, _on_folder_done)
        else:
            dialog.set_title("Choose a Background Photo")
            try:
                img_filter = _make_image_filter()
                store = Gio.ListStore.new(Gtk.FileFilter)
                store.append(img_filter)
                dialog.set_filters(store)
                dialog.set_default_filter(img_filter)
            except Exception:
                pass

            def _on_file_done(dlg: Any, res: Any) -> None:
                used_fallback = False
                try:
                    gfile = dlg.open_finish(res)
                    chosen = gfile.get_path() if gfile is not None else None
                    _commit_picked_path(chosen)
                except Exception as exc:
                    if not _is_user_cancel(exc):
                        _log_startup(f"FileDialog.open failed ({exc}); trying fallback")
                        used_fallback = _open_fallback_chooser()
                        if not used_fallback:
                            push_toast("Background", f"Photo picker failed: {exc}")
                finally:
                    if not used_fallback:
                        _release_modal()

            dialog.open(parent_win, None, _on_file_done)

    def hide_apps() -> None:
        _cancel_overlay_blur_timer("apps")
        win = state_box["windows"].get("apps")
        if state_box["apps_show_src"]:
            GLib.source_remove(state_box["apps_show_src"])
            state_box["apps_show_src"] = 0
        eval_view("dock", "window.__junoSetAppsOpen && window.__junoSetAppsOpen(false);")
        state_box["overlay_was_active"]["apps"] = False
        if win is not None and LayerShell is not None and LayerShell.is_supported():
            _set_layer_kb_mode(win, LayerShell.KeyboardMode.NONE)
        if win is None or not win.is_visible():
            state_box["apps_open"] = False
            _sync_desktop_clock_dim()
            return
        if not state_box["apps_open"]:
            _sync_desktop_clock_dim()
            return
        state_box["apps_open"] = False
        _sync_desktop_clock_dim()
        eval_view("apps", "window.__junoAppsAnimateOut && window.__junoAppsAnimateOut();")
        if state_box["apps_hide_src"]:
            GLib.source_remove(state_box["apps_hide_src"])

        def _finish_hide_apps() -> bool:
            state_box["apps_hide_src"] = 0
            if not state_box["apps_open"]:
                win.set_visible(False)
            return False

        state_box["apps_hide_src"] = GLib.timeout_add(220, _finish_hide_apps)

    def ensure_panel_window() -> Any:
        win = state_box["windows"].get("panel")
        if win is not None:
            return win
        gtk_app = state_box.get("gtk_app")
        if gtk_app is None:
            return None
        st_cur: ShellState = state_box["state"]
        panel_win = Gtk.ApplicationWindow(application=gtk_app)
        panel_win.set_title("Juno Control Panel")
        panel_win.set_decorated(False)
        if LayerShell is not None and LayerShell.is_supported():
            LayerShell.init_for_window(panel_win)
            LayerShell.set_layer(panel_win, LayerShell.Layer.OVERLAY)
            LayerShell.set_keyboard_mode(panel_win, LayerShell.KeyboardMode.ON_DEMAND)
        _apply_panel_geometry(
            panel_win,
            LayerShell,
            st_cur.orientation,
            st_cur.is_compact,
            st_cur.dock_edge,
        )
        panel_win.set_child(make_transparent_webview("panel", WEB_DIR / "control-panel.html"))
        _wire_overlay_blur_dismiss("panel", panel_win, hide_panel)
        panel_win.set_visible(False)
        state_box["windows"]["panel"] = panel_win
        return panel_win

    def ensure_search_window() -> Any:
        win = state_box["windows"].get("search")
        if win is not None:
            return win
        gtk_app = state_box.get("gtk_app")
        if gtk_app is None:
            return None
        search_win = Gtk.ApplicationWindow(application=gtk_app)
        search_win.set_title("Juno Search")
        search_win.set_decorated(False)
        search_win.set_default_size(592, 442)
        search_win.set_size_request(592, 442)
        if LayerShell is not None and LayerShell.is_supported():
            LayerShell.init_for_window(search_win)
            LayerShell.set_layer(search_win, LayerShell.Layer.OVERLAY)
            # Start NONE while hidden; upgraded to EXCLUSIVE while visible for instant typing
            LayerShell.set_keyboard_mode(search_win, LayerShell.KeyboardMode.NONE)
        search_win.set_child(make_transparent_webview("search", WEB_DIR / "spotlight.html"))
        _wire_overlay_blur_dismiss("search", search_win, lambda: toggle_search(False))
        search_win.set_visible(False)
        state_box["windows"]["search"] = search_win
        return search_win

    def ensure_apps_window() -> Any:
        win = state_box["windows"].get("apps")
        if win is not None:
            return win
        gtk_app = state_box.get("gtk_app")
        if gtk_app is None:
            return None
        st_cur: ShellState = state_box["state"]
        apps_win = Gtk.ApplicationWindow(application=gtk_app)
        apps_win.set_title("Juno Applications")
        apps_win.set_decorated(False)
        if LayerShell is not None and LayerShell.is_supported():
            LayerShell.init_for_window(apps_win)
            LayerShell.set_layer(apps_win, LayerShell.Layer.OVERLAY)
            # Start NONE while hidden; upgraded to EXCLUSIVE while visible so Escape works immediately
            LayerShell.set_keyboard_mode(apps_win, LayerShell.KeyboardMode.NONE)
        _apply_apps_geometry(apps_win, LayerShell, st_cur.dock_edge)
        apps_win.set_child(make_transparent_webview("apps", WEB_DIR / "apps-popover.html"))
        _wire_overlay_blur_dismiss("apps", apps_win, hide_apps)
        apps_win.set_visible(False)
        state_box["windows"]["apps"] = apps_win
        return apps_win

    def toggle_apps(force: bool | None = None) -> None:
        want_open = (not state_box["apps_open"]) if force is None else bool(force)
        if not want_open:
            hide_apps()
            return
        win = ensure_apps_window()
        if win is None:
            return
        if state_box["apps_hide_src"]:
            GLib.source_remove(state_box["apps_hide_src"])
            state_box["apps_hide_src"] = 0
        if state_box["apps_show_src"]:
            GLib.source_remove(state_box["apps_show_src"])
            state_box["apps_show_src"] = 0
        hide_panel()
        toggle_search(False)
        state_box["overlay_was_active"]["apps"] = False
        state_box["apps_open"] = True
        _sync_desktop_clock_dim()
        eval_view("dock", "window.__junoSetAppsOpen && window.__junoSetAppsOpen(true);")
        if LayerShell is not None and LayerShell.is_supported():
            _set_layer_kb_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
        if "apps" not in state_box["ready_views"]:
            state_box["pending_open"]["apps"] = True
            win.set_visible(True)
            win.present()
            return
        eval_view("apps", "window.__junoAppsPrepareIn && window.__junoAppsPrepareIn();")
        win.set_visible(True)
        win.present()

        def _start_apps_in() -> bool:
            state_box["apps_show_src"] = 0
            if state_box["apps_open"] and win.is_visible():
                eval_view("apps", "window.__junoAppsAnimateIn && window.__junoAppsAnimateIn();")
            return False

        state_box["apps_show_src"] = GLib.timeout_add(24, _start_apps_in)

    def show_panel(subview: str | None = None) -> None:
        _cancel_overlay_blur_timer("panel")
        win = ensure_panel_window()
        if win is None:
            return
        hide_apps()
        if state_box["panel_hide_src"]:
            GLib.source_remove(state_box["panel_hide_src"])
            state_box["panel_hide_src"] = 0
        if state_box["panel_show_src"]:
            GLib.source_remove(state_box["panel_show_src"])
            state_box["panel_show_src"] = 0
        already_visible = bool(state_box["panel_open"] and win.is_visible())
        state_box["overlay_was_active"]["panel"] = False
        state_box["panel_open"] = True
        if "panel" not in state_box["ready_views"]:
            state_box["pending_open"]["panel"] = subview or True
            win.set_visible(True)
            win.present()
            return
        if subview:
            eval_view("panel", f"window.__junoPanelView && window.__junoPanelView({json.dumps(subview)});")
        if already_visible:
            win.present()
            return
        eval_view("panel", "window.__junoPanelPrepareIn && window.__junoPanelPrepareIn();")
        win.set_visible(True)
        win.present()

        # Wait ~28ms after surface map before triggering double-rAF ease-out Glass Slide-In
        # so zwlr_layer_surface_v1 finishes mapping and never snaps under Test 2B or hardware GL.
        def _start_slide_in() -> bool:
            state_box["panel_show_src"] = 0
            if state_box["panel_open"] and win.is_visible():
                eval_view("panel", "window.__junoPanelAnimateIn && window.__junoPanelAnimateIn();")
                eval_view("panel", "window.__junoPanelOpened && window.__junoPanelOpened();")
            return False

        state_box["panel_show_src"] = GLib.timeout_add(28, _start_slide_in)

    def hide_panel() -> None:
        _cancel_overlay_blur_timer("panel")
        win = state_box["windows"].get("panel")
        if state_box["panel_show_src"]:
            GLib.source_remove(state_box["panel_show_src"])
            state_box["panel_show_src"] = 0
        if win is None or not win.is_visible():
            state_box["panel_open"] = False
            return
        if not state_box["panel_open"]:
            return
        state_box["panel_open"] = False
        eval_view("panel", "window.__junoPanelAnimateOut && window.__junoPanelAnimateOut();")
        if state_box["panel_hide_src"]:
            GLib.source_remove(state_box["panel_hide_src"])

        def _finish_hide() -> bool:
            state_box["panel_hide_src"] = 0
            if not state_box["panel_open"]:
                win.set_visible(False)
            return False

        state_box["panel_hide_src"] = GLib.timeout_add(240, _finish_hide)

    def toggle_panel(subview: str | None = None) -> None:
        win = state_box["windows"].get("panel")
        if state_box["panel_open"] and win is not None and win.is_visible() and subview is None:
            hide_panel()
        else:
            show_panel(subview)

    def toggle_search(force: bool | None = None) -> None:
        _cancel_overlay_blur_timer("search")
        win = state_box["windows"].get("search")
        cur_vis = bool(win is not None and win.is_visible())
        next_vis = (not cur_vis) if force is None else bool(force)
        if next_vis:
            win = ensure_search_window()
            if win is None:
                return
            if state_box["search_hide_src"]:
                GLib.source_remove(state_box["search_hide_src"])
                state_box["search_hide_src"] = 0
            hide_panel()
            hide_apps()
            state_box["jn_commands"] = load_guide_commands()
            state_box["quick_files"] = scan_quick_files()
            broadcast_state()
            state_box["overlay_was_active"]["search"] = False
            state_box["search_open"] = True
            _sync_desktop_clock_dim()
            if LayerShell is not None and LayerShell.is_supported():
                _set_layer_kb_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
            win.set_visible(True)
            win.present()
            if "search" not in state_box["ready_views"]:
                state_box["pending_open"]["search"] = True
                return
            eval_view("search", "window.__junoSearchFocus && window.__junoSearchFocus();")
        elif win is not None and win.is_visible():
            state_box["overlay_was_active"]["search"] = False
            state_box["search_open"] = False
            _sync_desktop_clock_dim()
            if LayerShell is not None and LayerShell.is_supported():
                _set_layer_kb_mode(win, LayerShell.KeyboardMode.NONE)
            eval_view("search", "window.__junoSearchAnimateOut && window.__junoSearchAnimateOut();")
            if state_box["search_hide_src"]:
                GLib.source_remove(state_box["search_hide_src"])

            def _hide_search() -> bool:
                state_box["search_hide_src"] = 0
                win.set_visible(False)
                return False

            state_box["search_hide_src"] = GLib.timeout_add(220, _hide_search)
        else:
            state_box["search_open"] = False
            _sync_desktop_clock_dim()

    def reload_from_disk() -> None:
        prev: ShellState = state_box["state"]
        fresh = load_shell_state()
        state_box["state"] = fresh
        dock_win = state_box["windows"].get("dock")
        apps_win = state_box["windows"].get("apps")
        panel_win = state_box["windows"].get("panel")
        if dock_win is not None and prev.dock_edge != fresh.dock_edge:
            _apply_dock_game_mode_geometry(
                dock_win,
                LayerShell,
                fresh.dock_edge,
                game_mode=bool(state_box["game_mode"]),
                revealed=bool(state_box["dock_game_revealed"]),
            )
        if apps_win is not None and prev.dock_edge != fresh.dock_edge:
            _apply_apps_geometry(apps_win, LayerShell, fresh.dock_edge)
        if panel_win is not None and (
            prev.orientation != fresh.orientation
            or prev.is_compact != fresh.is_compact
            or prev.dock_edge != fresh.dock_edge
        ):
            state_box["panel_last_interaction_ts"] = time.monotonic()
            _cancel_overlay_blur_timer("panel")
            _apply_panel_geometry(
                panel_win,
                LayerShell,
                fresh.orientation,
                fresh.is_compact,
                fresh.dock_edge,
            )
        if prev.theme != fresh.theme:
            sync_zen_theme_async(fresh.theme)
        if prev.theme != fresh.theme or prev.wallpaper_mode != fresh.wallpaper_mode:
            state_box["optics"] = build_default_optical_payload(
                fresh.theme, wallpaper_mode=fresh.wallpaper_mode
            )
        broadcast_state()

    def refresh_windows_async(force: bool = False) -> None:
        def _bg() -> None:
            wins = query_niri_windows(tracked_minimized=state_box["minimized_windows"])
            sig = json.dumps(wins, sort_keys=True)
            if not force and sig == state_box["windows_sig"]:
                return
            state_box["windows_sig"] = sig
            state_box["windows_list"] = wins

            def _apply() -> bool:
                eval_view("dock", f"window.__junoSyncWindows && window.__junoSyncWindows({json.dumps(wins)});")
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_bg, daemon=True).start()

    def make_transparent_webview(name: str, html_file: Path) -> Any:
        cm = WebKit.UserContentManager()

        def on_msg(_mgr: Any, value: Any) -> None:
            try:
                if hasattr(value, "get_js_value"):
                    value = value.get_js_value()
                raw = value.to_string() if value.is_string() else value.to_json(0)
                msg = json.loads(raw)
            except Exception:
                return
            action = str(msg.get("action", "")).strip()

            if name == "panel" and action not in ("ready", "opticalSnapshot", "hidePanel"):
                state_box["panel_last_interaction_ts"] = time.monotonic()
                _cancel_overlay_blur_timer("panel")

            if action == "panelInteract":
                return

            if action == "ready":
                state_box["ready_views"].add(name)
                payload = json.dumps(
                    {
                        "state": state_box["state"].to_frontend_dict(),
                        "background": background_to_frontend(
                            state_box["background"], uri_scheme=JUNO_MEDIA_SCHEME
                        ),
                        "appThemes": state_box["app_themes"],
                        "clockWidget": state_box["clock_widget"],
                        "updateInfo": state_box["update_info"],
                        "updateChecking": state_box["update_checking"],
                        "optics": state_box["optics"],
                        "telemetry": state_box["telemetry"],
                        "alarms": state_box["alarms"],
                        "windows": state_box["windows_list"],
                        "jnCommands": state_box["jn_commands"],
                        "quickFiles": state_box["quick_files"],
                        "gameMode": state_box["game_mode"],
                        "gameModeBusy": state_box["game_mode_busy"],
                        "dnd": state_box["dnd"],
                    }
                )
                eval_view(name, f"window.__junoSyncState && window.__junoSyncState({payload});")
                if name == "desktop" and (state_box["locked"] or state_box["game_mode"]):
                    eval_view(
                        "desktop",
                        "window.__junoSetDesktopPaused && window.__junoSetDesktopPaused(true);",
                    )
                if name == "dock":
                    refresh_windows_async(force=True)
                pending = state_box["pending_open"].pop(name, None)
                if pending:
                    if name == "panel":
                        if isinstance(pending, str):
                            eval_view("panel", f"window.__junoPanelView && window.__junoPanelView({json.dumps(pending)});")
                        eval_view("panel", "window.__junoPanelAnimateIn && window.__junoPanelAnimateIn();")
                        eval_view("panel", "window.__junoPanelOpened && window.__junoPanelOpened();")
                    elif name == "apps":
                        eval_view("apps", "window.__junoAppsAnimateIn && window.__junoAppsAnimateIn();")
                    elif name == "search":
                        eval_view("search", "window.__junoSearchFocus && window.__junoSearchFocus();")
                if name == "panel" and state_box["pending_alarms"]:
                    for queued_alarm in list(state_box["pending_alarms"]):
                        eval_view(
                            "panel",
                            f"window.__junoAlarmTriggered && window.__junoAlarmTriggered({json.dumps(queued_alarm)});",
                        )
                    state_box["pending_alarms"].clear()
                return

            if action == "opticalSnapshot":
                opt = sanitize_optical_payload(
                    msg.get("payload"), fallback_theme=state_box["state"].theme
                )
                state_box["optics"] = opt
                broadcast_optics()
                return

            if state_box["locked"] and action != "ready":
                return

            if action == "launch":
                target = str(msg.get("app", ""))
                arg = str(msg.get("arg", ""))
                ok, info = launch_app(target, arg)
                if msg.get("closePanel", True):
                    hide_panel()
                if msg.get("closeSearch", True):
                    toggle_search(False)
                if msg.get("closeApps", True):
                    hide_apps()
                if not ok:
                    push_toast("Launcher", info)
                GLib.timeout_add(450, lambda: (refresh_windows_async() or False))
                return

            if action == "runTerminalCommand":
                cmd = str(msg.get("command", ""))
                ok, info = run_terminal_command(cmd)
                toggle_search(False)
                hide_apps()
                if not ok:
                    push_toast("Terminal", info)
                return

            if action == "openPath":
                ok, info = open_user_path(str(msg.get("path", "")))
                toggle_search(False)
                if not ok:
                    push_toast("Files", info)
                return

            if action == "focusWindow":
                win_id = msg.get("id")
                if isinstance(win_id, int):
                    hide_panel()
                    hide_apps()
                    toggle_search(False)

                    def _focus() -> None:
                        focus_or_raise_niri_window(win_id, state_box["minimized_windows"])
                        refresh_windows_async(force=True)
                    threading.Thread(target=_focus, daemon=True).start()
                return

            if action == "minimizeWindow":
                target = msg.get("id", msg.get("target", "focused"))
                def _min() -> None:
                    minimize_niri_window(target, state_box["minimized_windows"])
                    refresh_windows_async(force=True)
                threading.Thread(target=_min, daemon=True).start()
                return

            if action == "restoreWindow":
                target = msg.get("id", msg.get("target", "focused"))
                def _rest() -> None:
                    restore_niri_window(target, state_box["minimized_windows"])
                    refresh_windows_async(force=True)
                threading.Thread(target=_rest, daemon=True).start()
                return

            if action == "toggleMaximizeWindow":
                target = msg.get("id", msg.get("target", "focused"))
                def _tmax() -> None:
                    toggle_maximize_niri_window(target, state_box["maximized_windows"])
                    refresh_windows_async(force=True)
                threading.Thread(target=_tmax, daemon=True).start()
                return

            if action == "closeWindow":
                win_id = msg.get("id")
                if isinstance(win_id, int):
                    def _close() -> None:
                        state_box["minimized_windows"].pop(win_id, None)
                        state_box["maximized_windows"].pop(win_id, None)
                        close_niri_window(win_id)
                        refresh_windows_async(force=True)
                    threading.Thread(target=_close, daemon=True).start()
                return

            if action == "toggleApps":
                toggle_apps()
                return

            if action == "hideApps":
                hide_apps()
                return

            if action == "createAlarm":
                try:
                    updated, _ = create_alarm(
                        state_box["alarms"],
                        str(msg.get("time", "07:30")),
                        str(msg.get("label", "Alarm")),
                        msg.get("days") if isinstance(msg.get("days"), list) else [],
                    )
                    state_box["alarms"] = updated
                    save_alarms(updated)
                    broadcast_state()
                except ValueError as exc:
                    push_toast("Alarm", str(exc))
                return

            if action == "toggleAlarm":
                state_box["alarms"] = toggle_alarm(state_box["alarms"], str(msg.get("id", "")))
                save_alarms(state_box["alarms"])
                broadcast_state()
                return

            if action == "deleteAlarm":
                state_box["alarms"] = delete_alarm(state_box["alarms"], str(msg.get("id", "")))
                save_alarms(state_box["alarms"])
                broadcast_state()
                return

            if action == "snoozeAlarm":
                mins = int(msg.get("minutes", 5) or 5)
                state_box["alarms"] = snooze_alarm(state_box["alarms"], str(msg.get("id", "")), minutes=mins)
                save_alarms(state_box["alarms"])
                broadcast_state()
                push_toast("Alarm Snoozed", f"Will ring again in {mins} minutes")
                return

            if action == "dismissAlarm":
                state_box["alarms"] = dismiss_alarm(state_box["alarms"], str(msg.get("id", "")))
                save_alarms(state_box["alarms"])
                broadcast_state()
                return

            if action == "timerCue":
                cue_txt = str(msg.get("text", ""))[:16]
                tip_txt = str(msg.get("tooltip", ""))[:120]
                eval_view(
                    "dock",
                    f"window.__junoSetTimerCue && window.__junoSetTimerCue({json.dumps(cue_txt)}, {json.dumps(tip_txt)});",
                )
                return

            if action == "updateSettings":
                patch = msg.get("patch", {})
                if isinstance(patch, dict):
                    save_shell_updates(patch, sync_bridge=True)
                    wm_patch = patch.get("wallpaperMode")
                    photo_patch = patch.get("photoPath")
                    if wm_patch in ("theme", "cycle_24h"):
                        bg_upd = apply_background_patch(
                            state_box["background"],
                            {"mode": "dynamic", "dynamicStyle": wm_patch},
                        )
                        state_box["background"] = save_background_config(bg_upd)
                    elif wm_patch == "photo" or (
                        isinstance(photo_patch, str) and photo_patch.strip()
                    ):
                        pic_candidate = (
                            str(photo_patch).strip()
                            if isinstance(photo_patch, str) and photo_patch.strip()
                            else state_box["state"].photo_path
                        )
                        if pic_candidate:
                            bg_upd = apply_background_patch(
                                state_box["background"],
                                {"mode": "picture", "picturePath": pic_candidate},
                            )
                            state_box["background"] = save_background_config(bg_upd)
                    reload_from_disk()
                return

            if action == "updateBackground":
                patch = msg.get("patch", {})
                if isinstance(patch, dict):
                    updated = apply_background_patch(state_box["background"], patch)
                    state_box["background"] = save_background_config(updated)
                    if updated["mode"] == "dynamic":
                        save_shell_updates(
                            {"wallpaperMode": updated["dynamic_style"]},
                            sync_bridge=False,
                            sync_zen=False,
                        )
                        state_box["state"] = load_shell_state()
                    elif updated["mode"] == "picture" and updated.get("picture_path"):
                        save_shell_updates(
                            {"wallpaperMode": "photo", "photoPath": updated["picture_path"]},
                            sync_bridge=False,
                            sync_zen=False,
                        )
                        state_box["state"] = load_shell_state()
                    elif updated["mode"] == "video" and updated.get("video_path"):
                        save_shell_updates(
                            {"wallpaperMode": "video", "videoPath": updated["video_path"]},
                            sync_bridge=False,
                            sync_zen=False,
                        )
                        state_box["state"] = load_shell_state()
                    broadcast_state()
                return

            if action == "listMediaDir":
                req_path = str(msg.get("path", "") or "")
                req_mode = str(msg.get("mode", "image") or "image")
                req_id = msg.get("requestId")

                def _bg_list() -> None:
                    listing = list_media_dir(req_path, req_mode, uri_scheme=JUNO_MEDIA_SCHEME)
                    if req_id is not None:
                        listing["requestId"] = req_id

                    def _send_listing() -> bool:
                        eval_view(
                            name,
                            f"window.__junoMediaDirResult && window.__junoMediaDirResult({json.dumps(listing)});",
                        )
                        return False

                    GLib.idle_add(_send_listing)

                threading.Thread(target=_bg_list, daemon=True).start()
                return

            if action == "selectMediaPath":
                sel_kind = str(msg.get("kind", "photo") or "photo").strip().lower()
                sel_path = str(msg.get("path", "") or "").strip()
                ok_pick, saved_bg, err_pick = apply_picked_background_path(
                    state_box["background"], sel_kind, sel_path
                )
                if not ok_pick:
                    if err_pick:
                        push_toast("Background", err_pick)
                    eval_view(
                        name,
                        f"window.__junoMediaPickError && window.__junoMediaPickError({json.dumps(err_pick or 'Invalid selection')});",
                    )
                    return
                state_box["background"] = saved_bg
                if sel_kind in ("photo", "image") and saved_bg.get("picture_path"):
                    save_shell_updates(
                        {"wallpaperMode": "photo", "photoPath": saved_bg["picture_path"]},
                        sync_bridge=False,
                        sync_zen=False,
                    )
                    state_box["state"] = load_shell_state()
                elif sel_kind == "video" and saved_bg.get("video_path"):
                    save_shell_updates(
                        {"wallpaperMode": "video", "videoPath": saved_bg["video_path"]},
                        sync_bridge=False,
                        sync_zen=False,
                    )
                    state_box["state"] = load_shell_state()
                broadcast_state()
                return

            if action == "setDockGameReveal":
                if state_box["game_mode"]:
                    rev = bool(msg.get("revealed", False))
                    if rev != state_box["dock_game_revealed"]:
                        state_box["dock_game_revealed"] = rev
                        dock_w = state_box["windows"].get("dock")
                        if dock_w is not None:
                            _apply_dock_game_mode_geometry(
                                dock_w,
                                LayerShell,
                                state_box["state"].dock_edge,
                                game_mode=True,
                                revealed=rev,
                            )
                return

            if action == "browseBackgroundPhoto":
                open_background_picker("photo")
                return

            if action == "browseBackgroundFolder":
                open_background_picker("folder")
                return

            if action == "nextSlideshowImage":
                updated, changed = advance_slideshow(state_box["background"], force=True)
                if changed:
                    state_box["background"] = save_background_config(updated)
                    broadcast_state()
                return

            if action == "checkUpdates":
                if state_box["update_checking"]:
                    return
                raw_ch = msg.get("channel")
                if raw_ch is None:
                    raw_ch = state_box["update_info"].get("channel") or "stable"
                try:
                    channel = validate_update_channel(raw_ch)
                except ValueError as exc:
                    push_toast("System Updates", str(exc))
                    return
                state_box["update_checking"] = True
                broadcast_state()

                def _bg_check() -> None:
                    res = check_for_updates(channel=channel)
                    fresh = get_update_status()

                    def _apply() -> bool:
                        state_box["update_checking"] = False
                        state_box["update_info"] = fresh
                        broadcast_state()
                        if not res.get("ok"):
                            push_toast("System Updates", str(res.get("error") or "Update check failed"))
                        elif res.get("update_available"):
                            push_toast("Update Available", f"{res.get('target_ref')} ({res.get('remote_commit')})")
                        else:
                            push_toast("System Updates", f"Juno OS is up to date ({fresh.get('version')})")
                        return False

                    GLib.idle_add(_apply)

                threading.Thread(target=_bg_check, daemon=True).start()
                return

            if action == "applyUpdates":
                if state_box["update_checking"]:
                    return
                raw_ch = msg.get("channel")
                if raw_ch is None:
                    raw_ch = state_box["update_info"].get("channel") or "stable"
                try:
                    channel = validate_update_channel(raw_ch)
                except ValueError as exc:
                    push_toast("System Updates", str(exc))
                    return
                hide_panel()
                state_box["update_checking"] = True
                broadcast_state()

                def _bg_apply() -> None:
                    ok, info = run_juno_update_apply(channel)
                    fresh = get_update_status()

                    def _finish_apply() -> bool:
                        state_box["update_checking"] = False
                        state_box["update_info"] = fresh
                        broadcast_state()
                        push_toast("System Updates", info if ok else f"Update failed: {info}")
                        return False

                    GLib.idle_add(_finish_apply)

                threading.Thread(target=_bg_apply, daemon=True).start()
                return

            if action == "togglePanel":
                subview = msg.get("view")
                toggle_panel(str(subview) if subview else None)
                return

            if action == "showPanel":
                subview = msg.get("view")
                show_panel(str(subview) if subview else None)
                return

            if action == "hidePanel":
                hide_panel()
                return

            if action == "toggleSearch":
                toggle_search()
                return

            if action == "hideSearch":
                toggle_search(False)
                return

            if action == "setPanelExtraHeight":
                # Kept as a no-op for IPC compatibility: panel_win stays at a steady height
                # and #setScroll scrolls internally to avoid mid-transition layer_surface resize glitches.
                return

            if action == "systemAction":
                kind = str(msg.get("kind", ""))
                val = msg.get("value")
                if kind == "screenshot":
                    hide_panel()
                    def _do_shot() -> None:
                        ok, info = trigger_screenshot()
                        GLib.idle_add(push_toast, "Screenshot", info if ok else info)
                    threading.Thread(target=_do_shot, daemon=True).start()
                elif kind == "volume":
                    threading.Thread(target=set_volume, args=(int(val or 0),), daemon=True).start()
                    state_box["telemetry"]["volume"] = int(val or 0)
                    broadcast_state()
                elif kind == "mute":
                    muted = bool(val) if val is not None else not state_box["telemetry"].get("muted", False)
                    threading.Thread(target=toggle_mute, args=(muted,), daemon=True).start()
                    state_box["telemetry"]["muted"] = muted
                    broadcast_state()
                elif kind == "brightness":
                    threading.Thread(target=set_brightness, args=(int(val or 100),), daemon=True).start()
                    eval_view("desktop", f"window.__junoSetBrightness && window.__junoSetBrightness({int(val or 100)});")
                elif kind == "wifi":
                    enabled = bool(val)
                    threading.Thread(target=set_wifi, args=(enabled,), daemon=True).start()
                    state_box["telemetry"]["wifi"] = enabled
                    broadcast_state()
                elif kind == "bluetooth":
                    threading.Thread(target=set_bluetooth, args=(bool(val),), daemon=True).start()
                elif kind == "nightLight":
                    enabled = bool(val)
                    threading.Thread(target=set_night_light, args=(enabled,), daemon=True).start()
                    save_shell_updates({"nightLight": enabled}, sync_bridge=False)
                    reload_from_disk()
                elif kind == "powerProfile":
                    threading.Thread(target=set_power_profile, args=(str(val or "Balanced"),), daemon=True).start()
                elif kind == "playChime":
                    threading.Thread(target=play_alert_chime, daemon=True).start()
                elif kind == "suspend":
                    set_session_locked(True)
                    threading.Thread(target=suspend_system, daemon=True).start()
                elif kind == "reboot":
                    threading.Thread(target=reboot_system, daemon=True).start()
                elif kind == "shutdown":
                    threading.Thread(target=shutdown_system, daemon=True).start()
                elif kind == "gameMode":
                    if state_box["game_mode_busy"] or not state_box["game_mode_op_lock"].acquire(
                        blocking=False
                    ):
                        broadcast_state()
                        return
                    want_on = bool(val) if val is not None else (not state_box["game_mode"])
                    state_box["game_mode_busy"] = True
                    broadcast_state()

                    def _toggle_gm() -> None:
                        op_err = ""
                        try:
                            res = (
                                enter_game_mode(mode="manual")
                                if want_on
                                else exit_game_mode()
                            )
                            if not res.get("ok", True):
                                warns = res.get("warnings") or []
                                op_err = "; ".join(str(w) for w in warns) or "Game Mode warning"
                        except Exception as exc:
                            op_err = str(exc)
                            _log_startup(f"gameMode toggle failed: {exc}")

                        def _finish_gm() -> bool:
                            try:
                                actual = is_game_mode_active()
                                state_box["game_mode_busy"] = False
                                set_game_mode_shell_fn = state_box.get("set_game_mode_shell")
                                if callable(set_game_mode_shell_fn):
                                    set_game_mode_shell_fn(actual)
                                else:
                                    state_box["game_mode"] = actual
                                    broadcast_state()
                                if op_err:
                                    push_toast("Game Mode", op_err)
                            finally:
                                try:
                                    state_box["game_mode_op_lock"].release()
                                except RuntimeError:
                                    pass
                            return False

                        GLib.idle_add(_finish_gm)

                    threading.Thread(target=_toggle_gm, daemon=True).start()
                elif kind == "notify":
                    push_toast(str(msg.get("title", "Juno OS")), str(msg.get("body", "")))
                return

            if action == "updateAppThemes":
                patch = msg.get("patch", {})
                if isinstance(patch, dict):
                    state_box["app_themes"] = save_app_theme_overrides(patch)
                    if "shell" in patch and str(patch["shell"]).strip().lower() != "follow":
                        save_shell_updates({"theme": str(patch["shell"]).strip().lower()}, sync_bridge=True)
                        reload_from_disk()
                        return
                    broadcast_state()
                return

            if action == "updateClockWidget":
                patch = msg.get("patch", {})
                if isinstance(patch, dict):
                    state_box["clock_widget"] = save_clock_widget_config(patch)
                    broadcast_state()
                return

            if action == "setClockEditMode":
                want_edit = bool(msg.get("enabled", False))
                if want_edit:
                    hide_panel()
                eval_view(
                    "desktop",
                    f"window.__junoSetClockEditMode && window.__junoSetClockEditMode({json.dumps(want_edit)});",
                )
                return

            if action == "hwRequest":
                req_id = msg.get("requestId")
                op = str(msg.get("op", "")).strip()
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

                def _run_hw() -> None:
                    res: dict[str, Any] = {"ok": False, "error": "Hardware API unavailable"}
                    if _hw_api is not None:
                        try:
                            if op == "wifiScan":
                                res = _hw_api.wifi_scan(rescan=bool(params.get("rescan", False)))
                            elif op == "wifiRadio":
                                res = _hw_api.wifi_set_radio(bool(params.get("enabled", True)))
                            elif op == "wifiConnect":
                                res = _hw_api.wifi_connect(
                                    str(params.get("ssid", "")),
                                    password=str(params.get("password", "")),
                                    autoconnect=bool(params.get("autoconnect", True)),
                                )
                            elif op == "wifiDisconnect":
                                res = _hw_api.wifi_disconnect(str(params.get("device", "")))
                            elif op == "wifiForget":
                                res = _hw_api.wifi_forget(str(params.get("ssid", "")))
                            elif op == "wifiProperties":
                                res = _hw_api.wifi_properties(str(params.get("ssid", "")))
                            elif op == "wifiShare":
                                res = _hw_api.wifi_share_credentials()
                            elif op == "btStatus":
                                res = _hw_api.bluetooth_status()
                            elif op == "btPower":
                                res = _hw_api.bluetooth_set_power(bool(params.get("enabled", True)))
                            elif op == "btScan":
                                res = _hw_api.bluetooth_scan(int(params.get("seconds", 5) or 5))
                            elif op == "btDevice":
                                res = _hw_api.bluetooth_device_action(
                                    str(params.get("mac", "")),
                                    str(params.get("deviceAction", "")),
                                )
                            elif op == "btAudioProfile":
                                res = _hw_api.bluetooth_set_audio_profile(
                                    str(params.get("mac", "")),
                                    str(params.get("profile", "")),
                                )
                            elif op == "devicesList":
                                res = _hw_api.list_connected_devices()
                            elif op == "ejectUsb":
                                res = _hw_api.safe_eject_usb_drive(str(params.get("device", "")))
                            elif op == "powerStatus":
                                res = _hw_api.read_power_telemetry()
                            elif op == "powerProfile":
                                res = _hw_api.set_power_profile(str(params.get("profile", "balanced")))
                                if res.get("ok"):
                                    save_shell_updates({"powerMode": res.get("profile", "balanced")}, sync_bridge=False, sync_zen=False)
                            elif op == "shareStatus":
                                mgr = state_box.get("share_manager")
                                res = mgr.status() if mgr is not None else {"ok": False, "active": False}
                            elif op == "shareStart":
                                mgr = state_box.get("share_manager")
                                files = params.get("files") if isinstance(params.get("files"), list) else []
                                res = mgr.start(files) if mgr is not None else {"ok": False, "active": False}
                            elif op == "shareStop":
                                mgr = state_box.get("share_manager")
                                res = mgr.stop() if mgr is not None else {"ok": False, "active": False}
                            elif op == "shareBluetooth":
                                res = _hw_api.send_file_via_bluetooth(str(params.get("path", "")))
                            else:
                                res = {"ok": False, "error": f"Unknown hwRequest op: {op}"}
                        except Exception as exc:
                            res = {"ok": False, "error": str(exc)}

                    reply = {"requestId": req_id, "op": op, "result": res}

                    def _send_hw() -> bool:
                        eval_view(
                            name,
                            f"window.__junoHwResult && window.__junoHwResult({json.dumps(reply)});",
                        )
                        return False

                    GLib.idle_add(_send_hw)

                threading.Thread(target=_run_hw, daemon=True).start()
                return

            if action == "refreshTelemetry":
                def _poll() -> None:
                    tel = read_system_telemetry()
                    def _apply() -> bool:
                        state_box["telemetry"] = tel
                        broadcast_state()
                        return False
                    GLib.idle_add(_apply)
                threading.Thread(target=_poll, daemon=True).start()

        cm.connect("script-message-received::junoShell", on_msg)
        cm.register_script_message_handler("junoShell")

        wv = WebKit.WebView(user_content_manager=cm)
        wv.set_hexpand(True)
        wv.set_vexpand(True)

        rgba = Gdk.RGBA()
        rgba.red = 0.0
        rgba.green = 0.0
        rgba.blue = 0.0
        rgba.alpha = 0.0
        wv.set_background_color(rgba)

        # Suppress WebKit's default right-click context menu so desktop.html owns context menus cleanly
        wv.connect("context-menu", lambda *_args: True)

        settings = wv.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_allow_file_access_from_file_urls(True)
        settings.set_enable_webgl(not state_box["state"].is_compact)
        if hasattr(settings, "set_media_playback_requires_user_gesture"):
            settings.set_media_playback_requires_user_gesture(False)
        if name in ("dock", "panel", "search", "apps"):
            _disable_webkit_partial_damage(WebKit, settings)

        wv.load_uri(html_file.resolve().as_uri())
        state_box["views"][name] = wv
        return wv

    def on_activate(gtk_app: Any) -> None:
        state_box["gtk_app"] = gtk_app
        # Strip ALL GTK4 / Adwaita window borders, dark-mode `.csd` 1px outlines, and window shadows
        # at USER priority so transparent layer-shell windows never draw a faint rectangular frame.
        provider = Gtk.CssProvider()
        provider.load_from_string(
            "window, window.background, window.csd, window.solid-csd, "
            ".background, .csd, contents, popover, webview { "
            "background: transparent; background-color: rgba(0, 0, 0, 0); "
            "background-image: none; box-shadow: none; "
            "border: none; border-width: 0; border-style: none; border-color: transparent; border-radius: 0; "
            "outline: none; outline-width: 0; outline-style: none; outline-color: transparent; "
            "margin: 0; padding: 0; }"
        )
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                getattr(Gtk, "STYLE_PROVIDER_PRIORITY_USER", Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION),
            )

        st: ShellState = state_box["state"]

        # Fast Login Startup: spawn ONLY Desktop + Dock immediately (2 WebProcesses instead of 5).
        # 1. Desktop Layer (Layer::Background)
        desk_win = Gtk.ApplicationWindow(application=gtk_app)
        desk_win.set_title("Juno Desktop")
        desk_win.set_decorated(False)
        if LayerShell is not None and LayerShell.is_supported():
            LayerShell.init_for_window(desk_win)
            LayerShell.set_layer(desk_win, LayerShell.Layer.BACKGROUND)
            LayerShell.set_anchor(desk_win, LayerShell.Edge.TOP, True)
            LayerShell.set_anchor(desk_win, LayerShell.Edge.BOTTOM, True)
            LayerShell.set_anchor(desk_win, LayerShell.Edge.LEFT, True)
            LayerShell.set_anchor(desk_win, LayerShell.Edge.RIGHT, True)
            LayerShell.set_exclusive_zone(desk_win, -1)
            LayerShell.set_keyboard_mode(desk_win, LayerShell.KeyboardMode.NONE)
        desk_win.set_child(make_transparent_webview("desktop", WEB_DIR / "desktop.html"))
        state_box["windows"]["desktop"] = desk_win
        desk_win.present()

        # 2. Floating Pill Dock (Layer::Top, exclusive_zone=74 floating notch)
        dock_win = Gtk.ApplicationWindow(application=gtk_app)
        dock_win.set_title("Juno Dock")
        dock_win.set_decorated(False)
        if LayerShell is not None and LayerShell.is_supported():
            LayerShell.init_for_window(dock_win)
            LayerShell.set_layer(dock_win, LayerShell.Layer.TOP)
            LayerShell.set_keyboard_mode(dock_win, LayerShell.KeyboardMode.NONE)
        _apply_dock_geometry(dock_win, LayerShell, st.dock_edge)
        dock_win.set_child(make_transparent_webview("dock", WEB_DIR / "dock.html"))
        state_box["windows"]["dock"] = dock_win
        dock_win.present()

        # 3. Defer Control Panel warm-up ~1.5s after Desktop + Dock paint (or immediate on boot_notes / Super_L).
        # Spotlight (`search`) and Grouped Apps (`apps`) are 100% lazy-created on first click!
        if bool(st.boot_notes):
            show_panel()
        else:
            def _warm_panel_deferred() -> bool:
                ensure_panel_window()
                return False

            GLib.timeout_add(1500, _warm_panel_deferred)

        def hide_overlays_immediately() -> None:
            for timer_key in (
                "panel_show_src",
                "panel_hide_src",
                "apps_show_src",
                "apps_hide_src",
                "search_hide_src",
            ):
                if state_box[timer_key]:
                    GLib.source_remove(state_box[timer_key])
                    state_box[timer_key] = 0
            state_box["pending_open"].clear()
            state_box["panel_open"] = False
            state_box["apps_open"] = False
            state_box["search_open"] = False
            _sync_desktop_clock_dim()
            eval_view("dock", "window.__junoSetAppsOpen && window.__junoSetAppsOpen(false);")
            for overlay_name in ("panel", "search", "apps"):
                _cancel_overlay_blur_timer(overlay_name)
                state_box["overlay_was_active"][overlay_name] = False
                win = state_box["windows"].get(overlay_name)
                if win is not None:
                    if overlay_name in ("search", "apps") and LayerShell is not None and LayerShell.is_supported():
                        _set_layer_kb_mode(win, LayerShell.KeyboardMode.NONE)
                    if win.is_visible():
                        win.set_visible(False)

        def set_session_locked(locked: bool) -> None:
            if locked:
                state_box["locked"] = True
                hide_overlays_immediately()
                eval_view("desktop", "window.__junoSetDesktopPaused && window.__junoSetDesktopPaused(true);")
            else:
                state_box["locked"] = False
                reconcile_shell_game_mode_state(set_game_mode_shell)

        def set_dock_hidden(hidden: bool) -> None:
            state_box["dock_hidden"] = bool(hidden)
            dock_w = state_box["windows"].get("dock")
            if dock_w is not None:
                dock_w.set_visible(not state_box["dock_hidden"])

        def set_dnd(enabled: bool) -> None:
            state_box["dnd"] = bool(enabled)
            broadcast_state()

        def set_game_mode_shell(active: bool) -> None:
            is_gm = bool(active)
            state_box["game_mode"] = is_gm
            state_box["dnd"] = is_gm
            state_box["dock_game_revealed"] = False
            dock_w = state_box["windows"].get("dock")
            if is_gm:
                hide_overlays_immediately()
                if dock_w is not None and not state_box["dock_hidden"]:
                    dock_w.set_visible(True)
                    _apply_dock_game_mode_geometry(
                        dock_w,
                        LayerShell,
                        state_box["state"].dock_edge,
                        game_mode=True,
                        revealed=False,
                    )
                eval_view("desktop", "window.__junoSetDesktopPaused && window.__junoSetDesktopPaused(true);")
            else:
                if dock_w is not None:
                    _apply_dock_game_mode_geometry(
                        dock_w,
                        LayerShell,
                        state_box["state"].dock_edge,
                        game_mode=False,
                        revealed=False,
                    )
                    dock_w.set_visible(not state_box["dock_hidden"])
                if not state_box["locked"]:
                    eval_view("desktop", "window.__junoSetDesktopPaused && window.__junoSetDesktopPaused(false);")
            broadcast_state()

        state_box["set_game_mode_shell"] = set_game_mode_shell

        # Resync dock visibility, desktop FX pause, and DND if Game Mode survived recovery on startup
        if state_box["game_mode"] or is_game_mode_active():
            reconcile_shell_game_mode_state(set_game_mode_shell)

        # IPC listener sharing $XDG_RUNTIME_DIR/juno-shell.sock with Rust `juno-shell`
        def handle_ipc(action: str, payload: dict[str, str]) -> None:
            def _dispatch() -> bool:
                if not is_ipc_allowed_while_locked(action, state_box["locked"]):
                    return False
                if action == "toggle-panel":
                    toggle_panel()
                elif action == "show-panel":
                    show_panel()
                elif action == "hide-panel":
                    hide_panel()
                elif action == "open-settings":
                    show_panel("settings")
                elif action == "toggle-search":
                    toggle_search()
                elif action == "reload-config":
                    reload_from_disk()
                elif action == "pause-desktop":
                    set_session_locked(True)
                elif action == "resume-desktop":
                    set_session_locked(False)
                elif action in ("lock-reboot", "lock-poweroff"):
                    # Direct allowlisted systemctl reboot/poweroff — never unlocks session
                    threading.Thread(
                        target=handle_lock_power_ipc,
                        args=(action,),
                        kwargs={"locked": state_box["locked"]},
                        daemon=True,
                    ).start()
                elif action == "game-mode-enter":
                    set_game_mode_shell(True)
                elif action == "game-mode-exit":
                    set_game_mode_shell(False)
                elif action == "set-dock-hidden":
                    set_dock_hidden(payload.get("value") == "true")
                elif action == "set-dnd":
                    set_dnd(payload.get("value") == "true")
                elif action == "minimize-window":
                    tgt = payload.get("target", "focused")
                    def _ipc_min() -> None:
                        minimize_niri_window(tgt, state_box["minimized_windows"])
                        refresh_windows_async(force=True)
                    threading.Thread(target=_ipc_min, daemon=True).start()
                elif action == "restore-window":
                    tgt = payload.get("target", "focused")
                    def _ipc_rest() -> None:
                        restore_niri_window(tgt, state_box["minimized_windows"])
                        refresh_windows_async(force=True)
                    threading.Thread(target=_ipc_rest, daemon=True).start()
                elif action == "toggle-maximize":
                    tgt = payload.get("target", "focused")
                    def _ipc_max() -> None:
                        toggle_maximize_niri_window(tgt, state_box["maximized_windows"])
                        refresh_windows_async(force=True)
                    threading.Thread(target=_ipc_max, daemon=True).start()
                elif action == "notify":
                    push_toast(payload.get("title", "Juno OS"), payload.get("body", ""))
                return False

            GLib.idle_add(_dispatch)

        ipc_srv = IpcServer(handle_ipc)
        ipc_srv.start()
        state_box["ipc"] = ipc_srv

        # 2-second mtime watcher for shell.toml & boot.toml (live sync with Juno v2 & manual edits)
        shell_p = expand_path(DEFAULT_SHELL_TOML)
        boot_p = expand_path(DEFAULT_BOOT_TOML)
        mtimes = {
            "shell": shell_p.stat().st_mtime if shell_p.is_file() else 0.0,
            "boot": boot_p.stat().st_mtime if boot_p.is_file() else 0.0,
        }

        def watch_configs() -> bool:
            s_m = shell_p.stat().st_mtime if shell_p.is_file() else 0.0
            b_m = boot_p.stat().st_mtime if boot_p.is_file() else 0.0
            if s_m != mtimes["shell"] or b_m != mtimes["boot"]:
                mtimes["shell"] = s_m
                mtimes["boot"] = b_m
                reload_from_disk()
            return True

        GLib.timeout_add_seconds(2, watch_configs)

        # 12-second background telemetry refresh (battery, volume, Wi-Fi, RAM)
        def refresh_tel() -> bool:
            def _bg() -> None:
                tel = read_system_telemetry()
                def _apply() -> bool:
                    state_box["telemetry"] = tel
                    broadcast_state()
                    return False
                GLib.idle_add(_apply)
            threading.Thread(target=_bg, daemon=True).start()
            return True

        GLib.timeout_add_seconds(12, refresh_tel)

        # 1.5-second low-overhead `niri msg -j windows` tab strip watcher
        def poll_windows() -> bool:
            refresh_windows_async()
            return True

        GLib.timeout_add(1500, poll_windows)

        # 5-second wall-clock alarm watcher (fires even when Control Panel is closed; suppressed while locked)
        def poll_alarms() -> bool:
            if state_box["locked"]:
                return True
            due, updated = check_due_alarms(state_box["alarms"], fired_keys=state_box["fired_alarms"])
            if updated != state_box["alarms"]:
                state_box["alarms"] = updated
                save_alarms(updated)
                broadcast_state()
            if due:
                threading.Thread(target=play_alert_chime, daemon=True).start()
                ensure_panel_window()
                for alarm in due:
                    push_toast(f"Alarm · {alarm['time']}", alarm.get("label", "Alarm"))
                    if "panel" in state_box["ready_views"]:
                        eval_view(
                            "panel",
                            f"window.__junoAlarmTriggered && window.__junoAlarmTriggered({json.dumps(alarm)});",
                        )
                    else:
                        state_box["pending_alarms"].append(alarm)
                show_panel()
            return True

        GLib.timeout_add_seconds(5, poll_alarms)

        # 5-second slideshow rotation check (supports `30s`..`daily` intervals; pauses while locked/game_mode)
        def poll_slideshow() -> bool:
            if state_box["locked"] or state_box["game_mode"]:
                return True
            bg = state_box["background"]
            if bg.get("mode") != "slideshow" or not bg.get("slideshow_folder"):
                return True
            updated, changed = advance_slideshow(bg, force=False)
            if changed:
                state_box["background"] = save_background_config(updated)
                broadcast_state()
            return True

        GLib.timeout_add_seconds(5, poll_slideshow)

    def on_shutdown(_gtk_app: Any) -> None:
        ipc_srv = state_box.get("ipc")
        if ipc_srv is not None:
            ipc_srv.stop()

    app.connect("activate", on_activate)
    app.connect("shutdown", on_shutdown)
    return int(app.run([]))


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.check_deps:
        ok, msg = check_gi_deps()
        print(msg)
        return 0 if ok else 1

    if args.dry_run:
        st = load_shell_state()
        try:
            dry_socket = str(socket_path())
        except RuntimeError:
            dry_socket = "$XDG_RUNTIME_DIR/juno-shell.sock"
        print(
            json.dumps(
                {
                    "mode": "dry-run",
                    "socket": dry_socket,
                    "web_dir": str(WEB_DIR),
                    "pages_present": {
                        p: (WEB_DIR / p).is_file()
                        for p in (
                            "desktop.html",
                            "dock.html",
                            "apps-popover.html",
                            "control-panel.html",
                            "spotlight.html",
                            "lock.html",
                        )
                    },
                    "state": st.to_frontend_dict(),
                },
                indent=2,
            )
        )
        return 0

    # Client IPC flags
    ipc_map = [
        (args.toggle_panel, "toggle-panel"),
        (args.show_panel, "show-panel"),
        (args.hide_panel, "hide-panel"),
        (args.toggle_search, "toggle-search"),
        (args.reload_config, "reload-config"),
    ]
    for flag, cmd in ipc_map:
        if flag:
            ok, err = send_command(cmd)
            if not ok:
                print(f"[juno-shell-ui] {err}", file=sys.stderr)
                return 1
            return 0

    for opt_val, cmd_name in (
        (args.minimize_window, "minimize-window"),
        (args.restore_window, "restore-window"),
        (args.toggle_maximize, "toggle-maximize"),
    ):
        if opt_val is not None:
            ok, err = send_command(f"{cmd_name} {opt_val}")
            if not ok:
                print(f"[juno-shell-ui] {err}", file=sys.stderr)
                return 1
            return 0

    if args.notify:
        title, body = args.notify
        ok, err = send_command(f"notify {title}\t{body}")
        if not ok:
            print(f"[juno-shell-ui] {err}", file=sys.stderr)
            return 1
        return 0

    return run_shell_daemon()


if __name__ == "__main__":
    raise SystemExit(main())
