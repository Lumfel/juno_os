#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Prototype-Accurate Liquid Glass Terminal (`juno-terminal`).

Frameless floating Wayland window (`Gtk.WindowHandle` + WebKitGTK 6.0) backed by a
real interactive Linux `bash` PTY, live-synced across all 10 official Juno themes from
`~/.config/juno/shell.toml`, with `? Guide` / Auto-Search reading `~/.config/juno/commands.toml`.
"""

from __future__ import annotations

import argparse
import base64
from collections.abc import Callable
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import load_shell_state  # noqa: E402
from host.floating_window import check_floating_gi_deps, run_floating_webkit_app  # noqa: E402
from host.pty_backend import PtySession, format_display_cwd, load_guide_commands  # noqa: E402


class PtyOutputCoalescer:
    """Coalesce high-rate PTY output chunks into ~16ms frames with bounded RAM backpressure.

    Prevents flood commands (`yes`, `cat huge.log`) from scheduling tens of thousands of
    `GLib.idle_add` + WebKit IPC messages per second on 4 GB RAM Celeron systems.
    """

    def __init__(
        self,
        *,
        schedule_timeout: Callable[[int, Callable[[], bool]], int],
        push_b64: Callable[[str], None],
        interval_ms: int = 16,
        max_pending_bytes: int = 262_144,
        max_flush_bytes: int = 131_072,
    ) -> None:
        self._schedule_timeout = schedule_timeout
        self._push_b64 = push_b64
        self._interval_ms = max(4, int(interval_ms))
        self._max_pending = max(8192, int(max_pending_bytes))
        self._max_flush = max(4096, int(max_flush_bytes))
        self._cond = threading.Condition()
        self._buf = bytearray()
        self._timer_active = False
        self._closed = False

    def push(self, chunk: bytes) -> None:
        if not chunk:
            return
        should_schedule = False
        with self._cond:
            while len(self._buf) >= self._max_pending and not self._closed:
                # Natural PTY backpressure: pause draining master_fd briefly so the kernel
                # TTY buffer throttles runaway producers (`yes`) at zero extra RAM.
                self._cond.wait(timeout=0.03)
            if self._closed:
                return
            self._buf.extend(chunk)
            if not self._timer_active:
                self._timer_active = True
                should_schedule = True
        if should_schedule:
            self._schedule_timeout(self._interval_ms, self._on_timer)

    def flush_now(self) -> bool:
        """Drain all currently buffered bytes immediately (used before clean exit)."""
        batches: list[bytes] = []
        with self._cond:
            while self._buf:
                take = min(len(self._buf), self._max_flush)
                batches.append(bytes(self._buf[:take]))
                del self._buf[:take]
            self._timer_active = False
            self._cond.notify_all()
        for raw in batches:
            self._push_b64(base64.b64encode(raw).decode("ascii"))
        return bool(batches)

    def _on_timer(self) -> bool:
        batch = b""
        keep_running = False
        with self._cond:
            if self._closed or not self._buf:
                self._timer_active = False
                self._cond.notify_all()
                return False
            take = min(len(self._buf), self._max_flush)
            batch = bytes(self._buf[:take])
            del self._buf[:take]
            keep_running = bool(self._buf) and not self._closed
            if not keep_running:
                self._timer_active = False
            self._cond.notify_all()
        if batch:
            self._push_b64(base64.b64encode(batch).decode("ascii"))
        return keep_running

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._buf.clear()
            self._timer_active = False
            self._cond.notify_all()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse terminal flags while preserving `-e <prog> <args...>` verbatim without word-splitting.

    Splits explicitly at the first `-e` / `--command` token so child arguments containing spaces,
    quotes, `&`, parentheses, `--` separators, or child flags (`--dry-run`, `--yes`, `-f`) are
    never intercepted or altered by `juno-terminal`'s own ArgumentParser.
    """
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    cmd_tail: list[str] = []
    for idx, tok in enumerate(raw_argv):
        if tok in ("-e", "--command"):
            cmd_tail = list(raw_argv[idx + 1 :])
            if cmd_tail and cmd_tail[0] == "--":
                cmd_tail = cmd_tail[1:]
            raw_argv = raw_argv[:idx]
            break

    parser = argparse.ArgumentParser(
        description="Juno OS Phase 4 — Liquid Glass Terminal backed by real bash PTY"
    )
    parser.add_argument("--cwd", default="", help="Initial working directory")
    parser.add_argument(
        "-e",
        "--command",
        nargs=argparse.REMAINDER,
        default=[],
        help="Execute command inside the terminal PTY instead of interactive bash",
    )
    parser.add_argument("--check-deps", action="store_true", help="Verify GTK4 + WebKitGTK 6.0 GI deps")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved config, guide commands, and exit")
    ns = parser.parse_args(raw_argv)
    if cmd_tail:
        ns.command = cmd_tail
    return ns


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.check_deps:
        ok, msg = check_floating_gi_deps()
        print(msg)
        return 0 if ok else 1

    start_cwd = os.path.expanduser(args.cwd) if args.cwd else os.getcwd()
    if not os.path.isdir(start_cwd):
        start_cwd = str(Path.home())

    guide_cmds = load_guide_commands()
    if args.dry_run:
        st = load_shell_state()
        print(
            json.dumps(
                {
                    "app": "juno-terminal",
                    "theme": st.theme,
                    "hardware_profile": st.hardware_profile,
                    "html": str(WEB_DIR / "terminal.html"),
                    "html_exists": (WEB_DIR / "terminal.html").is_file(),
                    "cwd": format_display_cwd(start_cwd),
                    "guide_command_count": len(guide_cmds),
                },
                indent=2,
            )
        )
        return 0

    session_box: dict[str, Any] = {
        "pty": None,
        "coalescer": None,
        "cwd": format_display_cwd(start_cwd),
    }

    def on_ready(ctx: dict[str, Any]) -> None:
        GLib = ctx["GLib"]
        ctx["eval_js"](
            f"window.__junoSetGuideCommands && window.__junoSetGuideCommands({json.dumps(guide_cmds)});"
        )

        def _send_b64(b64: str) -> None:
            if not ctx.get("closed"):
                ctx["eval_js"](f"window.__junoPtyData && window.__junoPtyData({json.dumps(b64)});")

        coalescer = PtyOutputCoalescer(
            schedule_timeout=GLib.timeout_add,
            push_b64=_send_b64,
            interval_ms=16,
        )
        session_box["coalescer"] = coalescer

        def _on_output(chunk: bytes) -> None:
            coalescer.push(chunk)

        def _on_exit(_code: int) -> None:
            def _close() -> bool:
                coalescer.flush_now()
                coalescer.close()
                win = ctx.get("window")
                if win is not None and not ctx.get("closed"):
                    win.close()
                return False

            GLib.idle_add(_close)

        pty_sess = PtySession(
            cwd=start_cwd,
            command=args.command if args.command else None,
            on_output=_on_output,
            on_exit=_on_exit,
        )
        session_box["pty"] = pty_sess
        pty_sess.start()

        # Keep Terminal header ultra-clean (no cwd pill clutter)
        def _poll_cwd() -> bool:
            if ctx.get("closed"):
                return False
            sess = session_box.get("pty")
            if sess is not None:
                cur = sess.read_cwd()
                if cur and cur != session_box["cwd"]:
                    session_box["cwd"] = cur
            return True

        GLib.timeout_add(1500, _poll_cwd)

    def on_js_message(data: dict[str, Any], ctx: dict[str, Any]) -> None:
        action = str(data.get("action", "")).strip()
        sess: PtySession | None = session_box.get("pty")
        if action == "input" and sess is not None:
            sess.write(str(data.get("data", "")))
        elif action == "resize" and sess is not None:
            try:
                sess.resize(int(data.get("cols", 88)), int(data.get("rows", 24)))
            except Exception:
                pass
        elif action == "cwdChanged":
            raw = str(data.get("cwd", "")).strip()
            if raw:
                session_box["cwd"] = format_display_cwd(raw)

    def on_shutdown(_ctx: dict[str, Any]) -> None:
        coal: PtyOutputCoalescer | None = session_box.get("coalescer")
        if coal is not None:
            coal.close()
            session_box["coalescer"] = None
        sess: PtySession | None = session_box.get("pty")
        if sess is not None:
            sess.close()
            session_box["pty"] = None

    return run_floating_webkit_app(
        app_id="org.junoos.terminal",
        title="Terminal",
        glyph="",
        html_file=WEB_DIR / "terminal.html",
        width=740,
        height=440,
        initial_badge="",
        app_theme_key="terminal",
        variant="terminal",
        on_js_message=on_js_message,
        on_ready=on_ready,
        on_shutdown=on_shutdown,
    )


if __name__ == "__main__":
    raise SystemExit(main())
