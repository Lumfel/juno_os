"""Juno OS 1.0 Phase 4 — Unix Domain Socket IPC compatible with Rust `juno-shell`."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import threading
from typing import Callable


def socket_path() -> Path:
    """Resolve `$XDG_RUNTIME_DIR/juno-shell.sock`, failing closed if unset."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime:
        raise RuntimeError(
            "XDG_RUNTIME_DIR is unset; refusing unsafe /tmp fallback for juno-shell.sock"
        )
    runtime_dir = Path(runtime)
    if not runtime_dir.is_absolute():
        raise RuntimeError(
            f"XDG_RUNTIME_DIR must be an absolute path (got {runtime!r})"
        )
    return runtime_dir / "juno-shell.sock"


def is_daemon_running(sock_path: Path | None = None) -> bool:
    """Return True if an active `juno-shell` / `juno-shell-ui` daemon owns the Unix socket."""
    if not hasattr(socket, "AF_UNIX"):
        return False
    try:
        target = sock_path or socket_path()
    except RuntimeError:
        return False
    if not target.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            s.connect(str(target))
            return True
    except OSError:
        return False


def send_command(cmd_line: str, sock_path: Path | None = None) -> tuple[bool, str]:
    """Send a single-line IPC command to the running shell daemon."""
    try:
        target = sock_path or socket_path()
    except RuntimeError as exc:
        return False, str(exc)
    if not hasattr(socket, "AF_UNIX"):
        return False, "AF_UNIX unsupported on this platform"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(str(target))
            s.sendall((cmd_line.strip() + "\n").encode("utf-8"))
        return True, ""
    except OSError as exc:
        return False, f"juno-shell daemon not running ({target}): {exc}"


def parse_ipc_line(raw: str) -> tuple[str, dict[str, str]] | None:
    """Parse newline IPC protocol shared with Rust `juno-shell` (`Super_L`, `--notify`, etc.)."""
    trimmed = raw.strip()
    if not trimmed:
        return None
    if trimmed in (
        "toggle-panel",
        "show-panel",
        "hide-panel",
        "reload-config",
        "toggle-search",
        "toggle-suite",
        "open-settings",
        "pause-desktop",
        "resume-desktop",
        "lock-reboot",
        "lock-poweroff",
        "game-mode-enter",
        "game-mode-exit",
    ):
        return trimmed, {}
    for bool_cmd in ("set-dock-hidden", "set-dnd"):
        if trimmed == bool_cmd:
            return bool_cmd, {"value": "true"}
        if trimmed.startswith(f"{bool_cmd} "):
            raw_val = trimmed[len(bool_cmd) + 1 :].strip().lower()
            is_true = raw_val in ("1", "true", "on", "yes")
            return bool_cmd, {"value": "true" if is_true else "false"}
    for win_cmd in ("minimize-window", "restore-window", "toggle-maximize"):
        if trimmed == win_cmd:
            return win_cmd, {"target": "focused"}
        if trimmed.startswith(f"{win_cmd} "):
            target = trimmed[len(win_cmd) + 1 :].strip() or "focused"
            return win_cmd, {"target": target}
    if trimmed.startswith("notify "):
        rest = trimmed[len("notify ") :]
        parts = rest.split("\t", 1)
        title = parts[0] if parts and parts[0] else "Juno OS"
        body = parts[1] if len(parts) > 1 else ""
        return "notify", {"title": title, "body": body}
    return None


class IpcServer:
    """Background Unix socket listener invoking `on_command(action, payload)`."""

    def __init__(
        self,
        on_command: Callable[[str, dict[str, str]], None],
        sock_path: Path | None = None,
    ) -> None:
        self._on_command = on_command
        self._path = sock_path or socket_path()
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not hasattr(socket, "AF_UNIX"):
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists() or self._path.is_symlink():
            try:
                self._path.unlink()
            except OSError:
                pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old_umask = os.umask(0o177)
        try:
            srv.bind(str(self._path))
            os.chmod(self._path, 0o600)
        finally:
            os.umask(old_umask)
        srv.listen(16)
        srv.settimeout(0.5)
        self._sock = srv
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                with conn:
                    conn.settimeout(0.5)
                    data = conn.recv(4096).decode("utf-8", errors="replace")
                    for line in data.splitlines():
                        parsed = parse_ipc_line(line)
                        if parsed is not None:
                            action, payload = parsed
                            self._on_command(action, payload)
            except OSError:
                continue

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        try:
            if self._path.exists():
                self._path.unlink()
        except OSError:
            pass
