#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Fullscreen WebKitGTK 6.0 Boot (6.90s) & Smoked-Glass PAM Lockscreen.

Renders `web/lock.html` (exact pixel fidelity to `docs/juno_os_boot_start_animation_sequence_draft_under_7s.html`
with authentic 5-path Cool Ambient Clam & Pearl SVG) inside a fullscreen `gtk4-layer-shell`
`Layer::Overlay` (`KeyboardMode::Exclusive`) window, wired via JS -> Python -> `libpam`
(`host/pam_auth.py`). Zero hardcoded passwords; passphrase never logged or written to disk.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
LOG_FILE = Path("/tmp/juno-shell-ui.log")


def _log_lock(msg: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] [juno-lock-ui] {msg}"
    print(line, file=sys.stderr, flush=True)
    if sys.platform.startswith("linux"):
        try:
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import (  # noqa: E402
    VALID_THEMES,
    apply_renderer_env_defaults,
    load_shell_state,
)
from host.ipc import send_command  # noqa: E402
from host.pam_auth import current_username, verify_pam_passphrase  # noqa: E402
from host.system_bridge import execute_lock_power_action  # noqa: E402


def configure_vm_env_before_gtk() -> dict[str, str]:
    st = load_shell_state()
    return apply_renderer_env_defaults(
        hw_profile=st.hardware_profile,
        effective_edition=st.edition,
    )


def can_close_lockscreen(action: str, *, mode: str, auth_ok: bool) -> bool:
    """Strict Python-side lockscreen close gate.

    - `unlockComplete` is permitted ONLY when `_pam_worker` has verified PAM (`auth_ok == True`).
    - `previewComplete` is permitted ONLY when launched explicitly in `--preview-boot` mode (`mode == "preview"`).
    """
    if action == "unlockComplete":
        return bool(auth_ok)
    if action == "previewComplete":
        return mode == "preview"
    return False


def handle_lock_power_message(
    power_action: Any,
    *,
    mode: str,
    power_executor: Any = execute_lock_power_action,
) -> tuple[bool, str]:
    """Handle a confirmed lock-screen Restart / Power Off request without unlocking.

    - Disabled in `--preview-boot` mode (`mode == "preview"`).
    - Strictly allowlists `"reboot"` and `"poweroff"` via `power_executor` (`shell=False`).
    - Never grants unlock or closes the lockscreen window.
    """
    if mode == "preview":
        return False, "Power actions disabled in boot preview mode"
    if not isinstance(power_action, str):
        return False, "Invalid power action"
    key = power_action.strip().lower()
    if key not in ("reboot", "poweroff"):
        return False, f"Unsupported power action: {power_action!r}"
    return power_executor(key)


def _acquire_single_instance_lock() -> Any | None:
    """Acquire non-blocking exclusive flock in `$XDG_RUNTIME_DIR` to prevent stacked lockscreens."""
    if not sys.platform.startswith("linux"):
        return None
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime:
        return None
    try:
        import fcntl

        lock_path = Path(runtime) / "juno-lock-ui.lock"
        fh = lock_path.open("w", encoding="utf-8")
        os.chmod(lock_path, 0o600)
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.write(f"{os.getpid()}\n")
        fh.flush()
        return fh
    except OSError:
        return False


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 4 — WebKitGTK 6.0 6.90s Boot & PAM Lockscreen"
    )
    parser.add_argument("--boot", action="store_true", help="Play 6.90s boot sequence -> PAM lockscreen")
    parser.add_argument("--lock", action="store_true", help="Open smoked-glass PAM lockscreen immediately")
    parser.add_argument("--preview-boot", action="store_true", help="Play 6.90s boot preview & exit cleanly")
    parser.add_argument("--theme", type=str, default=None, help="Override final landing theme key")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved boot config and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    mode = "lock"
    if args.preview_boot:
        mode = "preview"
    elif args.boot:
        mode = "boot"

    st = load_shell_state()
    landing_theme = st.final_landing_theme
    if args.theme and args.theme.strip().lower() in VALID_THEMES:
        landing_theme = args.theme.strip().lower()

    username = current_username()
    owner_name = st.owner_display_name or username

    init_payload = {
        "mode": mode,
        "username": username,
        "ownerName": owner_name,
        "finalTheme": landing_theme,
        "tension": st.slingshot_tension,
        "waveMode": st.wave_energy,
        "isCompact": st.is_compact,
        "isVirtualBox": st.is_virtualbox,
        "bootEnabled": st.boot_enabled,
        "timeFormat": st.time_format,
    }

    if args.dry_run:
        print(
            json.dumps(
                {
                    "mode": "dry-run",
                    "lock_html": str(WEB_DIR / "lock.html"),
                    "lock_html_exists": (WEB_DIR / "lock.html").is_file(),
                    "pam_only": True,
                    "config": init_payload,
                },
                indent=2,
            )
        )
        return 0

    instance_lock = _acquire_single_instance_lock()
    if instance_lock is False:
        _log_lock("lockscreen already active; skipping duplicate launch")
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

    app = Gtk.Application(
        application_id="org.junoos.lock.ui",
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )

    def on_activate(gtk_app: Any) -> None:
        ls_supported = bool(LayerShell is not None and LayerShell.is_supported())
        _log_lock(
            f"startup mode={mode} Gtk4LayerShell.is_supported()={ls_supported} "
            f"LD_PRELOAD={os.environ.get('LD_PRELOAD', '')!r} "
            f"GSK_RENDERER={os.environ.get('GSK_RENDERER', '')!r} "
            f"LIBGL_ALWAYS_SOFTWARE={os.environ.get('LIBGL_ALWAYS_SOFTWARE', '')!r} "
            f"WEBKIT_DISABLE_COMPOSITING_MODE={os.environ.get('WEBKIT_DISABLE_COMPOSITING_MODE', '')!r} "
            f"isVirtualBox={st.is_virtualbox} theme={landing_theme}"
        )

        provider = Gtk.CssProvider()
        provider.load_from_string(
            "window, window.background, .background, webview { "
            "background: transparent; background-color: rgba(0, 0, 0, 0); "
            "background-image: none; box-shadow: none; border: none; }"
        )
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        win = Gtk.ApplicationWindow(application=gtk_app)
        win.set_title("Juno OS Lock")
        win.set_decorated(False)
        win.set_default_size(1280, 800)
        if LayerShell is not None and LayerShell.is_supported():
            LayerShell.init_for_window(win)
            LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
            LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
            LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
            LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
            LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)
            LayerShell.set_exclusive_zone(win, -1)
            LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
        else:
            win.fullscreen()

        cm = WebKit.UserContentManager()
        wv = WebKit.WebView(user_content_manager=cm)
        wv.set_hexpand(True)
        wv.set_vexpand(True)
        rgba = Gdk.RGBA()
        rgba.red = 0.0
        rgba.green = 0.0
        rgba.blue = 0.0
        rgba.alpha = 0.0
        wv.set_background_color(rgba)
        wv.connect("context-menu", lambda *_args: True)

        settings = wv.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_allow_file_access_from_file_urls(True)

        def eval_js(code: str) -> None:
            wv.evaluate_javascript(code, -1, None, None, None, None, None)

        auth_in_flight = {"busy": False}
        power_in_flight = {"busy": False}
        auth_ok = {"v": False}
        allow_close = {"v": False}

        def _on_close_request(_win: Any) -> bool:
            # Inhibit closing unless authorized via PAM (`auth_ok["v"]`) or `--preview-boot`
            return not allow_close["v"]

        win.connect("close-request", _on_close_request)

        def on_msg(_mgr: Any, value: Any) -> None:
            try:
                if hasattr(value, "get_js_value"):
                    value = value.get_js_value()
                raw = value.to_string() if value.is_string() else value.to_json(0)
                msg = json.loads(raw)
            except Exception:
                return

            action = str(msg.get("action", "")).strip()
            if action == "ready":
                eval_js(f"window.__junoLockInit && window.__junoLockInit({json.dumps(init_payload)});")
                return

            if action == "authenticate":
                if auth_in_flight["busy"] or auth_ok["v"]:
                    return
                passphrase = str(msg.get("passphrase", ""))
                auth_in_flight["busy"] = True

                def _pam_worker() -> None:
                    ok, message = verify_pam_passphrase(username, passphrase)
                    if ok:
                        auth_ok["v"] = True
                    def _done() -> bool:
                        auth_in_flight["busy"] = False
                        eval_js(
                            f"window.__junoAuthResult && window.__junoAuthResult({json.dumps(ok)}, {json.dumps(message)});"
                        )
                        return False
                    GLib.idle_add(_done)

                threading.Thread(target=_pam_worker, daemon=True).start()
                return

            if action == "powerAction":
                if power_in_flight["busy"] or auth_ok["v"]:
                    return
                power_action = msg.get("powerAction", "")
                if mode == "preview":
                    eval_js(
                        "window.__junoPowerResult && window.__junoPowerResult(false, "
                        + json.dumps("Power actions disabled in boot preview mode")
                        + ");"
                    )
                    return
                power_in_flight["busy"] = True

                def _power_worker() -> None:
                    # Direct allowlisted systemctl execution — never unlocks or closes lockscreen
                    ok, message = handle_lock_power_message(power_action, mode=mode)
                    _log_lock(f"powerAction={power_action!r} ok={ok} msg={message!r}")

                    def _done() -> bool:
                        power_in_flight["busy"] = False
                        eval_js(
                            f"window.__junoPowerResult && window.__junoPowerResult({json.dumps(ok)}, {json.dumps(message)});"
                        )
                        return False

                    GLib.idle_add(_done)

                threading.Thread(target=_power_worker, daemon=True).start()
                return

            if action in ("unlockComplete", "previewComplete"):
                if can_close_lockscreen(action, mode=mode, auth_ok=auth_ok["v"]):
                    allow_close["v"] = True
                    win.close()
                else:
                    _log_lock(
                        f"rejected unauthorized close action={action!r} mode={mode!r} auth_ok={auth_ok['v']}"
                    )

        cm.connect("script-message-received::junoLock", on_msg)
        cm.register_script_message_handler("junoLock")

        wv.load_uri((WEB_DIR / "lock.html").resolve().as_uri())
        win.set_child(wv)
        win.present()

    # Pause desktop ambient canvas while fullscreen lock/boot overlay is active
    send_command("pause-desktop")

    def on_shutdown(_gtk_app: Any) -> None:
        send_command("resume-desktop")

    app.connect("activate", on_activate)
    app.connect("shutdown", on_shutdown)
    try:
        return int(app.run([]))
    finally:
        send_command("resume-desktop")
        if instance_lock not in (None, False):
            try:
                instance_lock.close()
            except OSError:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
