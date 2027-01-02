#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Windows 11-Inspired Liquid Glass Task Manager (`juno-monitor`).

Frameless floating Wayland window (`Gtk.WindowHandle` + WebKitGTK 6.0) displaying real
Linux `/proc` processes, CPU/Memory+zram/Disk/Network performance graphs, Startup Apps
(`niri` / `~/.config/autostart` / user systemd), and key Juno/system Services across
all 10 official Juno themes. Polls every 1.5s only while the window is open.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import signal
import sys
import threading
from typing import Any

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import load_shell_state  # noqa: E402
from host.floating_window import check_floating_gi_deps, run_floating_webkit_app  # noqa: E402
from host.game_mode import is_game_mode_active  # noqa: E402
from host.system_monitor import (  # noqa: E402
    SystemMonitorCollector,
    read_juno_services,
    read_startup_apps,
    terminate_process,
)


def should_pause_monitor_polling(signal_paused: bool, game_mode_active: bool) -> bool:
    """Return True when `/proc` polling should pause during Juno Game Mode."""
    return bool(signal_paused or game_mode_active)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 4 — Windows 11-Style Liquid Glass Task Manager"
    )
    parser.add_argument("--check-deps", action="store_true", help="Verify GTK4 + WebKitGTK 6.0 GI deps")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved config, sample summary, and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.check_deps:
        ok, msg = check_floating_gi_deps()
        print(msg)
        return 0 if ok else 1

    if args.dry_run:
        st = load_shell_state()
        collector = SystemMonitorCollector()
        sample = collector.sample()
        print(
            json.dumps(
                {
                    "app": "juno-monitor",
                    "theme": st.theme,
                    "hardware_profile": st.hardware_profile,
                    "html": str(WEB_DIR / "monitor.html"),
                    "html_exists": (WEB_DIR / "monitor.html").is_file(),
                    "cpu_cores": sample["cpu"]["cores"],
                    "memory_total_mb": sample["memory"]["totalMb"],
                    "process_count": len(sample["processes"]),
                },
                indent=2,
            )
        )
        return 0

    collector = SystemMonitorCollector()
    poll_busy = {"active": False}
    gm_pause = {"by_signal": False, "was_paused": False, "saw_state_active": False}

    if hasattr(signal, "SIGUSR1") and hasattr(signal, "SIGUSR2"):
        try:
            signal.signal(signal.SIGUSR1, lambda _s, _f: gm_pause.__setitem__("by_signal", True))
            signal.signal(signal.SIGUSR2, lambda _s, _f: gm_pause.__setitem__("by_signal", False))
        except (ValueError, OSError):
            pass

    def push_sample(ctx: dict[str, Any]) -> None:
        if ctx.get("closed") or poll_busy["active"]:
            return
        poll_busy["active"] = True
        GLib = ctx["GLib"]

        def _worker() -> None:
            try:
                snap = collector.sample()
            except Exception:
                snap = None
            finally:
                poll_busy["active"] = False

            if snap is None or ctx.get("closed"):
                return

            badge = f"CPU {snap['cpu']['pct']:.0f}% · RAM {snap['memory']['pct']:.0f}%"

            def _apply() -> bool:
                if not ctx.get("closed"):
                    ctx["set_badge"](badge)
                    ctx["eval_js"](
                        f"window.__junoMonitorSample && window.__junoMonitorSample({json.dumps(snap)});"
                    )
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def push_static_tabs(ctx: dict[str, Any]) -> None:
        if ctx.get("closed"):
            return
        GLib = ctx["GLib"]

        def _worker() -> None:
            startup = read_startup_apps()
            services = read_juno_services()
            payload = {"startup": startup, "services": services}

            def _apply() -> bool:
                if not ctx.get("closed"):
                    ctx["eval_js"](
                        f"window.__junoMonitorMeta && window.__junoMonitorMeta({json.dumps(payload)});"
                    )
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def on_ready(ctx: dict[str, Any]) -> None:
        GLib = ctx["GLib"]
        active_init = is_game_mode_active()
        if active_init:
            gm_pause["saw_state_active"] = True
        if should_pause_monitor_polling(gm_pause["by_signal"], active_init):
            gm_pause["was_paused"] = True
            ctx["set_badge"]("Paused · Game Mode")
        else:
            push_sample(ctx)
        push_static_tabs(ctx)

        def _tick() -> bool:
            if ctx.get("closed"):
                return False
            active_now = is_game_mode_active()
            if active_now:
                gm_pause["saw_state_active"] = True
            elif gm_pause["saw_state_active"]:
                # State file was cleared -> auto-clear signal latch even if SIGUSR2 was not sent
                gm_pause["saw_state_active"] = False
                gm_pause["by_signal"] = False
            paused = should_pause_monitor_polling(gm_pause["by_signal"], active_now)
            if paused:
                if not gm_pause["was_paused"]:
                    gm_pause["was_paused"] = True
                    ctx["set_badge"]("Paused · Game Mode")
                return True
            gm_pause["was_paused"] = False
            push_sample(ctx)
            return True

        GLib.timeout_add(1500, _tick)

    def on_js_message(data: dict[str, Any], ctx: dict[str, Any]) -> None:
        action = str(data.get("action", "")).strip()
        if action == "endTask":
            pid = data.get("pid")
            ok, msg = terminate_process(pid)
            res = {"ok": ok, "message": msg, "pid": pid}
            ctx["eval_js"](
                f"window.__junoEndTaskResult && window.__junoEndTaskResult({json.dumps(res)});"
            )
            if ok:
                push_sample(ctx)
        elif action == "refreshMeta":
            push_static_tabs(ctx)

    return run_floating_webkit_app(
        app_id="org.junoos.monitor",
        title="Task Manager",
        glyph="",
        html_file=WEB_DIR / "monitor.html",
        width=940,
        height=610,
        initial_badge="Live /proc",
        app_theme_key="monitor",
        on_js_message=on_js_message,
        on_ready=on_ready,
    )


if __name__ == "__main__":
    raise SystemExit(main())
