"""Juno OS 1.0 Phase 4 — Real Linux Bash PTY Backend & `commands.toml` Guide Loader.

Spawns a real interactive `bash` (or user login shell) inside a POSIX pseudo-terminal (`pty`)
with proper `TIOCSWINSZ` resize signaling, non-blocking background output streaming, live
`/proc/<pid>/cwd` tracking, and `~/.config/juno/commands.toml` command catalog parsing.
"""

from __future__ import annotations

from collections.abc import Mapping
import os
from pathlib import Path
import selectors
import shutil
import signal
import struct
import sys
import threading
import tomllib
from typing import Any, Callable

from host.config import sanitize_child_env

DEFAULT_COMMANDS_TOML = "~/.config/juno/commands.toml"
REPO_SCHEMA_COMMANDS_TOML = Path(__file__).resolve().parents[2] / "shell-rust" / "schemas" / "commands.toml"

BUILTIN_FALLBACK_GUIDE: list[dict[str, str]] = [
    {
        "id": "dev-git",
        "trigger": "jn /dev git",
        "category": "dev",
        "description": "List local code projects, active git branches, and GitHub remotes",
    },
    {
        "id": "apg",
        "trigger": "jn /apg",
        "category": "ai",
        "description": "List configured AI APIs and local providers (secret keys redacted)",
    },
    {
        "id": "devifer",
        "trigger": "jn /devifer",
        "category": "dev",
        "description": "Launch Devifer 3-pane code-project explorer with Dev Notes & deadlines",
    },
    {
        "id": "game-on",
        "trigger": "jn /game on",
        "category": "Game Mode",
        "description": "Enter Juno Game Mode (pause desktop FX, auto-hide dock, DND, profile tuning)",
    },
    {
        "id": "game-off",
        "trigger": "jn /game off",
        "category": "Game Mode",
        "description": "Exit Juno Game Mode and restore desktop, dock, and power profile",
    },
    {
        "id": "game-status",
        "trigger": "jn /game status",
        "category": "Game Mode",
        "description": "Show active Juno Game Mode status, profile guards, and runtime state",
    },
    {
        "id": "game-run",
        "trigger": "jn /game run",
        "category": "Game Mode",
        "description": "Launch a game wrapped in crash-safe Juno Game Mode (--hud, --keep-bridge)",
    },
    {
        "id": "update-check",
        "trigger": "jn /update check",
        "category": "System Updates",
        "description": "Check origin for newer Juno OS cloud releases (read-only git ls-remote)",
    },
    {
        "id": "update-apply",
        "trigger": "jn /update apply",
        "category": "System Updates",
        "description": "Create Timeshift snapshot, fast-forward repo, and redeploy changed layers",
    },
    {
        "id": "update-status",
        "trigger": "jn /update status",
        "category": "System Updates",
        "description": "Show current Juno OS version, commit, channel, and rollback snapshot",
    },
    {
        "id": "update-rollback",
        "trigger": "jn /update rollback",
        "category": "System Updates",
        "description": "Preview or restore the pre-update Timeshift rsync snapshot (--confirm)",
    },
]

GAME_MODE_COMMANDS_SPEC: tuple[dict[str, str], ...] = (
    {
        "id": "game-on",
        "trigger": "jn /game on",
        "category": "Game Mode",
        "description": "Enter Juno Game Mode (pause desktop FX, auto-hide dock, DND, profile tuning)",
        "handler": "builtin:game_mode",
    },
    {
        "id": "game-off",
        "trigger": "jn /game off",
        "category": "Game Mode",
        "description": "Exit Juno Game Mode and restore desktop, dock, and power profile",
        "handler": "builtin:game_mode",
    },
    {
        "id": "game-status",
        "trigger": "jn /game status",
        "category": "Game Mode",
        "description": "Show active Juno Game Mode status, profile guards, and runtime state",
        "handler": "builtin:game_mode",
    },
    {
        "id": "game-run",
        "trigger": "jn /game run",
        "category": "Game Mode",
        "description": "Launch a game wrapped in crash-safe Juno Game Mode (--hud, --keep-bridge)",
        "handler": "builtin:game_mode",
    },
)

UPDATE_COMMANDS_SPEC: tuple[dict[str, str], ...] = (
    {
        "id": "update-check",
        "trigger": "jn /update check",
        "category": "System Updates",
        "description": "Check origin for newer Juno OS cloud releases (read-only git ls-remote)",
        "handler": "builtin:juno_update",
    },
    {
        "id": "update-apply",
        "trigger": "jn /update apply",
        "category": "System Updates",
        "description": "Create Timeshift snapshot, fast-forward repo, and redeploy changed layers",
        "handler": "builtin:juno_update",
    },
    {
        "id": "update-status",
        "trigger": "jn /update status",
        "category": "System Updates",
        "description": "Show current Juno OS version, commit, channel, and rollback snapshot",
        "handler": "builtin:juno_update",
    },
    {
        "id": "update-rollback",
        "trigger": "jn /update rollback",
        "category": "System Updates",
        "description": "Preview or restore the pre-update Timeshift rsync snapshot (--confirm)",
        "handler": "builtin:juno_update",
    },
)


def _ensure_command_specs(
    specs: tuple[dict[str, str], ...],
    commands_toml: Path | None = None,
    schema_template: Path | None = None,
) -> list[str]:
    """Idempotently register `[[commands]]` entries in `commands.toml` without clobbering user entries."""
    target = commands_toml or Path(os.path.expanduser(DEFAULT_COMMANDS_TOML))
    template = schema_template or REPO_SCHEMA_COMMANDS_TOML
    target.parent.mkdir(parents=True, exist_ok=True)

    if not target.is_file():
        if template.is_file():
            raw = template.read_text(encoding="utf-8")
            target.write_text(raw.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        else:
            target.write_text("# Juno OS commands.toml\nschema_version = 1\n", encoding="utf-8", newline="\n")

    existing_ids: set[str] = set()
    existing_triggers: set[str] = set()
    try:
        with target.open("rb") as f:
            parsed = tomllib.load(f)
        for item in parsed.get("commands", []):
            if isinstance(item, dict):
                if item.get("id"):
                    existing_ids.add(str(item["id"]).strip())
                if item.get("trigger"):
                    existing_triggers.add(str(item["trigger"]).strip())
    except Exception:
        pass

    missing = [
        c for c in specs
        if c["id"] not in existing_ids and c["trigger"] not in existing_triggers
    ]
    if not missing:
        return []

    blocks: list[str] = []
    for c in missing:
        blocks.append(
            "\n[[commands]]\n"
            f'id = "{c["id"]}"\n'
            f'trigger = "{c["trigger"]}"\n'
            f'category = "{c["category"]}"\n'
            f'description = "{c["description"]}"\n'
            f'handler = "{c["handler"]}"\n'
            "show_in_guide = true\n"
        )

    base_text = target.read_text(encoding="utf-8").replace("\r\n", "\n").rstrip("\n")
    updated = base_text + "\n" + "".join(blocks)
    tmp = target.with_suffix(".toml.tmp")
    tmp.write_text(updated, encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return [c["trigger"] for c in missing]


def ensure_game_mode_commands(
    commands_toml: Path | None = None,
    schema_template: Path | None = None,
) -> list[str]:
    """Idempotently register `jn /game` entries in `commands.toml` without clobbering user entries."""
    return _ensure_command_specs(GAME_MODE_COMMANDS_SPEC, commands_toml, schema_template)


def ensure_update_commands(
    commands_toml: Path | None = None,
    schema_template: Path | None = None,
) -> list[str]:
    """Idempotently register `jn /update` entries in `commands.toml` without clobbering user entries."""
    return _ensure_command_specs(UPDATE_COMMANDS_SPEC, commands_toml, schema_template)

STANDARD_LINUX_GUIDE: list[dict[str, str]] = [
    {"id": "sys-free", "trigger": "free -h", "category": "system", "description": "Inspect live RAM & zram memory usage"},
    {"id": "sys-df", "trigger": "df -h", "category": "system", "description": "Inspect portable USB HDD ext4 mount & disk usage"},
    {"id": "sys-ufw", "trigger": "sudo ufw status", "category": "security", "description": "Verify firewall status & rules"},
    {"id": "sys-juno", "trigger": "juno-monitor", "category": "juno", "description": "Open Juno Liquid Glass Task Manager"},
    {"id": "sys-ls", "trigger": "ls -la", "category": "shell", "description": "List files in the current working directory"},
    {"id": "sys-clear", "trigger": "clear", "category": "shell", "description": "Clear terminal screen"},
]


def load_guide_commands(
    commands_toml: Path | None = None,
    schema_fallback: Path | None = None,
) -> list[dict[str, str]]:
    """Read `[[commands]]` from `~/.config/juno/commands.toml` (plus helpful built-ins)."""
    candidates = [
        commands_toml or Path(os.path.expanduser(DEFAULT_COMMANDS_TOML)),
        schema_fallback or REPO_SCHEMA_COMMANDS_TOML,
    ]
    parsed: list[dict[str, str]] = []
    seen: set[str] = set()

    for path in candidates:
        if not path.is_file():
            continue
        try:
            with path.open("rb") as f:
                data = tomllib.load(f)
            entries = data.get("commands", [])
            if isinstance(entries, list):
                for item in entries:
                    if not isinstance(item, dict):
                        continue
                    if item.get("show_in_guide", True) is False:
                        continue
                    trig = str(item.get("trigger", "")).strip()
                    if not trig or trig in seen:
                        continue
                    seen.add(trig)
                    parsed.append(
                        {
                            "id": str(item.get("id", trig)).strip(),
                            "trigger": trig,
                            "category": str(item.get("category", "juno")).strip() or "juno",
                            "description": str(item.get("description", "")).strip(),
                        }
                    )
            if parsed:
                break
        except Exception:
            continue

    if not parsed:
        for item in BUILTIN_FALLBACK_GUIDE:
            seen.add(item["trigger"])
            parsed.append(dict(item))

    for item in STANDARD_LINUX_GUIDE:
        if item["trigger"] not in seen:
            seen.add(item["trigger"])
            parsed.append(dict(item))

    return parsed


def build_pty_child_env(
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build a clean interactive PTY child environment (`LD_PRELOAD` and VM flags stripped)."""
    env = sanitize_child_env(base_env)
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    env["JUNO_TERMINAL"] = "1"
    # Clean Juno Terminal prompt matching the prototype (`juno ~ `)
    env.setdefault("PS1", r"\[\e[1;94m\]juno \W\[\e[0m\] ")
    return env


def format_display_cwd(raw_cwd: str, home_dir: str | None = None) -> str:
    """Format an absolute path cleanly with `~` prefix for the header working-directory badge."""
    if not raw_cwd:
        return "~"
    home = (home_dir or str(Path.home())).rstrip("/\\")
    if raw_cwd == home:
        return "~"
    if home and raw_cwd.startswith(home + "/"):
        return "~" + raw_cwd[len(home):]
    return raw_cwd


class PtySession:
    """Real Linux POSIX PTY session running interactive bash (or custom command)."""

    def __init__(
        self,
        *,
        cwd: str | None = None,
        command: list[str] | None = None,
        on_output: Callable[[bytes], None],
        on_exit: Callable[[int], None],
        cols: int = 92,
        rows: int = 26,
    ) -> None:
        self._cwd = cwd or str(Path.home())
        self._command = list(command) if command else []
        self._on_output = on_output
        self._on_exit = on_exit
        self._cols = max(20, int(cols))
        self._rows = max(6, int(rows))
        self._master_fd: int | None = None
        self._child_pid: int | None = None
        self._stop_evt = threading.Event()
        self._reader: threading.Thread | None = None

    @property
    def pid(self) -> int | None:
        return self._child_pid

    def start(self) -> bool:
        if not sys.platform.startswith("linux"):
            return False
        import fcntl
        import pty
        import termios

        shell = shutil.which("bash") or os.environ.get("SHELL") or "/bin/bash"
        argv = self._command if self._command else [shell, "-i"]
        start_dir = self._cwd if os.path.isdir(self._cwd) else str(Path.home())

        pid, master_fd = pty.fork()
        if pid == 0:
            # Child process (new session + process group leader created by pty.fork)
            try:
                os.chdir(start_dir)
            except OSError:
                pass
            env = build_pty_child_env(os.environ)
            try:
                os.execvpe(argv[0], argv, env)
            except OSError:
                os._exit(127)

        self._child_pid = pid
        self._master_fd = master_fd

        # Set initial PTY window size
        try:
            winsize = struct.pack("HHHH", self._rows, self._cols, 0, 0)
            fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsize)
        except OSError:
            pass

        # Make master_fd non-blocking for safe selector polling
        try:
            os.set_blocking(master_fd, False)
        except OSError:
            pass

        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        return True

    def _read_loop(self) -> None:
        fd = self._master_fd
        if fd is None:
            return
        sel = selectors.DefaultSelector()
        try:
            sel.register(fd, selectors.EVENT_READ)
            while not self._stop_evt.is_set():
                events = sel.select(timeout=0.05)
                if not events:
                    if self._child_pid is not None:
                        try:
                            wpid, status = os.waitpid(self._child_pid, os.WNOHANG)
                            if wpid == self._child_pid:
                                code = os.waitstatus_to_exitcode(status)
                                self._on_exit(code)
                                break
                        except ChildProcessError:
                            self._on_exit(0)
                            break
                    continue
                for _key, _mask in events:
                    try:
                        chunk = os.read(fd, 8192)
                    except BlockingIOError:
                        continue
                    except OSError:
                        chunk = b""
                    if not chunk:
                        self._on_exit(0)
                        return
                    self._on_output(chunk)
        finally:
            try:
                sel.close()
            except Exception:
                pass

    def write(self, data: str | bytes) -> bool:
        fd = self._master_fd
        if fd is None or self._stop_evt.is_set():
            return False
        raw = data.encode("utf-8", errors="replace") if isinstance(data, str) else data
        try:
            os.write(fd, raw)
            return True
        except OSError:
            return False

    def resize(self, cols: int, rows: int) -> None:
        self._cols = max(20, min(320, int(cols)))
        self._rows = max(6, min(120, int(rows)))
        fd = self._master_fd
        if fd is None or not sys.platform.startswith("linux"):
            return
        try:
            import fcntl
            import termios

            winsize = struct.pack("HHHH", self._rows, self._cols, 0, 0)
            fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
            if self._child_pid:
                os.kill(self._child_pid, signal.SIGWINCH)
        except OSError:
            pass

    def read_cwd(self) -> str:
        """Inspect `/proc/<pid>/cwd` to keep the titlebar working-directory badge live."""
        if not self._child_pid or not sys.platform.startswith("linux"):
            return format_display_cwd(self._cwd)
        try:
            resolved = os.readlink(f"/proc/{self._child_pid}/cwd")
            return format_display_cwd(resolved)
        except OSError:
            return format_display_cwd(self._cwd)

    def close(self) -> None:
        """Terminate the entire PTY process group, join reader thread, then close `master_fd`."""
        self._stop_evt.set()
        pid = self._child_pid
        self._child_pid = None
        if pid is not None:
            for sig in (signal.SIGHUP, signal.SIGTERM):
                sent_pg = False
                if hasattr(os, "killpg"):
                    try:
                        os.killpg(pid, sig)
                        sent_pg = True
                    except OSError:
                        sent_pg = False
                if not sent_pg:
                    try:
                        os.kill(pid, sig)
                    except OSError:
                        pass
                try:
                    wpid, _ = os.waitpid(pid, os.WNOHANG)
                    if wpid == pid:
                        pid = None
                        break
                except ChildProcessError:
                    pid = None
                    break
                except OSError:
                    break

        reader = self._reader
        self._reader = None
        if (
            reader is not None
            and reader.is_alive()
            and reader is not threading.current_thread()
        ):
            reader.join(timeout=0.5)

        fd = self._master_fd
        self._master_fd = None
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

        if pid is not None:
            try:
                os.waitpid(pid, os.WNOHANG)
            except OSError:
                pass
