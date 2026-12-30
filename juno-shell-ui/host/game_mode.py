#!/usr/bin/env python3
"""Juno OS 1.0 — Stage A Juno Game Mode State Machine & CLI (`juno-game-mode`).

Subcommands:
  on       Enter Juno Game Mode (manual session; reversible, idempotent)
  off      Exit Juno Game Mode and restore all saved settings (idempotent)
  toggle   Atomically toggle Juno Game Mode on/off (bound to Super+Shift+G)
  status   Display current Game Mode status, detected profile, and skipped hooks
  recover  Recover leftover `run` Game Mode state if `owner_pid` died or rebooted
  run      Launch `<cmd...>` inside crash-safe Game Mode (SIGINT/SIGTERM/SIGHUP/SIGQUIT/EXIT cleanup)

Flags:
  --keep-bridge   Keep `juno-bridge` daemon untouched (recorded in state)
  --hud           Export `MANGOHUD=1` for launched game processes (`run` / state)
  --dry-run       Report planned actions without modifying state or calling OS hooks
  --json          Emit structured JSON output (for `status` / automation)

Hard guardrails:
  - Reversible state stored strictly at `$XDG_RUNTIME_DIR/juno-game-mode.json` (`0o600`).
  - State transitions serialized with `fcntl.flock` on `$XDG_RUNTIME_DIR/juno-game-mode.lock` (`0o600`).
  - Zero hardcoded passwords, zero writes to `vendor/juno_v2`, LF line endings only.
"""

from __future__ import annotations

import argparse
import atexit
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import errno
import inspect
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Iterator
import urllib.request

try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - Windows unit-test host
    fcntl = None  # type: ignore[assignment]

UI_ROOT = Path(__file__).resolve().parents[1]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import load_hardware_info, sanitize_child_env  # noqa: E402
from host.ipc import send_command  # noqa: E402

VALID_PROFILES = ("virtualbox", "celeron_compact", "full_victus")
VALID_MODES = ("manual", "run")
OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_TOTAL_BUDGET_SEC = 2.5
MAX_STATE_FILE_BYTES = 262_144
MONITOR_SCRIPT_PATH = (Path(__file__).resolve().parent / "juno_monitor.py").resolve()

_INPROC_LOCK = threading.RLock()
_LOCK_TLS = threading.local()

# Known CPython flags that take NO separate argument vs flags that consume the next argv token
_PYTHON_NOARG_FLAGS = frozenset(
    {"-b", "-bb", "-B", "-d", "-E", "-i", "-I", "-O", "-OO", "-P", "-q", "-s", "-S", "-u", "-v", "-V"}
)
_PYTHON_ARG_FLAGS = frozenset({"-W", "-X", "--check-hash-based-pycs"})


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _validate_runtime_dir(rt_dir: Path) -> None:
    """Ensure runtime directory exists, is a real non-group/world-writable directory, and is owned by `os.getuid()`."""
    if not rt_dir.is_absolute():
        raise RuntimeError(f"Runtime directory must be an absolute path (got {str(rt_dir)!r})")
    try:
        st = os.lstat(rt_dir)
    except OSError as exc:
        raise RuntimeError(f"Runtime directory {rt_dir} does not exist or is inaccessible: {exc}") from exc
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RuntimeError(f"Runtime directory {rt_dir} must be a real directory (not a symlink)")
    if hasattr(os, "getuid"):
        expected_uid = os.getuid()
        if st.st_uid != expected_uid:
            raise RuntimeError(
                f"Runtime directory {rt_dir} is owned by uid {st.st_uid}, expected {expected_uid}"
            )
    if (os.name == "posix" or hasattr(os, "getuid")) and (st.st_mode & 0o022) != 0:
        raise RuntimeError(
            f"Runtime directory {rt_dir} has unsafe group/world write permissions ({ oct(stat.S_IMODE(st.st_mode)) })"
        )


def state_file_path(environ: dict[str, str] | None = None) -> Path:
    """Resolve `$XDG_RUNTIME_DIR/juno-game-mode.json`, validating existence, permissions, and UID ownership."""
    env = os.environ if environ is None else environ
    runtime = env.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime:
        raise RuntimeError(
            "XDG_RUNTIME_DIR is unset; refusing unsafe /tmp fallback for juno-game-mode.json"
        )
    rt_dir = Path(runtime)
    _validate_runtime_dir(rt_dir)
    return rt_dir / "juno-game-mode.json"


def lock_file_path_for(state_path: Path) -> Path:
    return state_path.parent / "juno-game-mode.lock"


@contextmanager
def game_mode_lock(
    state_path: Path,
    *,
    flock_fn: Callable[[int, int], None] | None = None,
) -> Iterator[Path]:
    """Acquire an exclusive re-entrant transition lock (`$XDG_RUNTIME_DIR/juno-game-mode.lock`, `0o600`, `O_NOFOLLOW`).

    Serializes concurrent `on` / `off` / `recover` / `run` state transitions across processes via
    `fcntl.flock(LOCK_EX)` and across in-process threads via `_INPROC_LOCK`, while allowing safe
    same-thread re-entry (e.g. `recover_game_mode` -> `exit_game_mode`) without self-deadlock.
    """
    parent = state_path.parent
    _validate_runtime_dir(parent)
    lpath = lock_file_path_for(state_path)

    with _INPROC_LOCK:
        held: set[str] | None = getattr(_LOCK_TLS, "held_locks", None)
        if held is None:
            held = set()
            _LOCK_TLS.held_locks = held
        key = str(lpath)
        if key in held:
            yield lpath
            return

        if lpath.is_symlink():
            raise RuntimeError(f"Refusing symlinked Game Mode lock file: {lpath}")

        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(lpath), flags, 0o600)
        locked = False
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise RuntimeError(f"Game Mode lock path is not a regular file: {lpath}")
            if hasattr(os, "getuid") and st.st_uid != os.getuid():
                raise RuntimeError(
                    f"Game Mode lock file {lpath} owned by uid {st.st_uid}, expected {os.getuid()}"
                )
            if hasattr(os, "fchmod"):
                try:
                    os.fchmod(fd, 0o600)
                except OSError:
                    pass

            lock_op = flock_fn
            if lock_op is None and fcntl is not None:
                lock_op = fcntl.flock
            if lock_op is not None:
                ex_flag = getattr(fcntl, "LOCK_EX", 2)
                lock_op(fd, ex_flag)
                locked = True

            held.add(key)
            try:
                yield lpath
            finally:
                held.discard(key)
        finally:
            if locked:
                un_flag = getattr(fcntl, "LOCK_UN", 8)
                unlock_op = flock_fn if flock_fn is not None else (fcntl.flock if fcntl is not None else None)
                if unlock_op is not None:
                    try:
                        unlock_op(fd, un_flag)
                    except OSError:
                        pass
            try:
                os.close(fd)
            except OSError:
                pass


def _parse_env_file_profile(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key.strip() == "JUNO_HARDWARE_PROFILE":
                cleaned = val.strip().strip('"').strip("'").lower()
                if cleaned in VALID_PROFILES:
                    return cleaned
    except OSError:
        return None
    return None


def detect_hardware_profile(
    *,
    env_paths: list[Path] | None = None,
    environ: dict[str, str] | None = None,
) -> str:
    """Detect active hardware profile from runtime/system `.env` files or TOML fallback."""
    env = os.environ if environ is None else environ
    candidates: list[Path] = []
    if env_paths is not None:
        candidates.extend(env_paths)
    else:
        rt = env.get("XDG_RUNTIME_DIR", "").strip()
        if rt:
            candidates.append(Path(rt) / "juno" / "hardware-profile.env")
        if hasattr(os, "getuid"):
            candidates.append(Path(f"/run/user/{os.getuid()}/juno/hardware-profile.env"))
        candidates.append(Path("/etc/juno/hardware-profile.env"))

    for cand in candidates:
        prof = _parse_env_file_profile(cand)
        if prof:
            return prof

    env_override = env.get("JUNO_HARDWARE_PROFILE", "").strip().lower()
    if env_override in VALID_PROFILES:
        return env_override

    hw = load_hardware_info()
    return hw.profile if hw.profile in VALID_PROFILES else "full_victus"


def profile_capabilities(profile: str) -> dict[str, Any]:
    """Return hardware-profile gated capabilities and explicitly skipped hooks."""
    prof = (profile or "full_victus").strip().lower()
    if prof == "virtualbox":
        return {
            "profile": "virtualbox",
            "shell_quiet": True,
            "sleep_inhibit": False,
            "power_profile": False,
            "gamemoderun": False,
            "ollama_unload": False,
            "skipped": ["powerprofilesctl", "systemd-inhibit", "gamemoded", "ollama-unload"],
        }
    if prof == "celeron_compact":
        return {
            "profile": "celeron_compact",
            "shell_quiet": True,
            "sleep_inhibit": True,
            "power_profile": False,
            "gamemoderun": False,
            "ollama_unload": False,
            "skipped": ["powerprofilesctl", "gamemoded", "ollama-unload"],
        }
    return {
        "profile": "full_victus",
        "shell_quiet": True,
        "sleep_inhibit": True,
        "power_profile": True,
        "gamemoderun": True,
        "ollama_unload": True,
        "skipped": [],
    }


def _sanitize_state_dict(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalize state JSON fields, distinguishing schema/type corruption from clean state."""
    active_val = raw.get("active")
    if not isinstance(active_val, bool):
        return None, f"Invalid 'active' field in state file (expected bool, got {type(active_val).__name__})"

    type_warnings: list[str] = []

    raw_mode = raw.get("mode")
    if raw_mode is None:
        # Backward compatibility: legacy state files with an integer owner_pid were created pre-mode
        mode = "run" if _is_strict_int(raw.get("owner_pid")) else "manual"
    elif isinstance(raw_mode, str) and raw_mode in VALID_MODES:
        mode = raw_mode
    else:
        type_warnings.append(f"invalid 'mode' ({raw_mode!r})")
        mode = "manual"

    raw_profile = raw.get("profile")
    if raw_profile is None:
        profile = "full_victus"
    elif isinstance(raw_profile, str) and raw_profile in VALID_PROFILES:
        profile = raw_profile
    elif isinstance(raw_profile, str):
        type_warnings.append(f"unknown 'profile' ({raw_profile!r})")
        profile = "full_victus"
    else:
        type_warnings.append(f"invalid 'profile' type ({type(raw_profile).__name__})")
        profile = "full_victus"

    def _opt_str(key: str) -> str | None:
        v = raw.get(key)
        if v is None:
            return None
        if isinstance(v, str):
            return v
        type_warnings.append(f"invalid {key!r} type ({type(v).__name__})")
        return None

    def _opt_bool(key: str, default: bool = False) -> bool:
        v = raw.get(key, default)
        if isinstance(v, bool):
            return v
        type_warnings.append(f"invalid {key!r} type ({type(v).__name__})")
        return default

    def _opt_pid(key: str) -> int | None:
        v = raw.get(key)
        if v is None:
            return None
        if _is_strict_int(v) and v > 1:
            return int(v)
        type_warnings.append(f"invalid {key!r} ({v!r})")
        return None

    def _opt_int(key: str) -> int | None:
        v = raw.get(key)
        if v is None:
            return None
        if _is_strict_int(v) and v >= 0:
            return int(v)
        type_warnings.append(f"invalid {key!r} ({v!r})")
        return None

    def _str_list(key: str) -> list[str]:
        v = raw.get(key)
        if v is None:
            return []
        if isinstance(v, list) and all(isinstance(x, str) for x in v):
            return list(v)
        type_warnings.append(f"invalid {key!r} (expected list[str])")
        if isinstance(v, list):
            return [str(x) for x in v if isinstance(x, (str, int, float))]
        return []

    raw_prev = raw.get("previous")
    prev_power: str | None = None
    prev_desktop_paused = False
    prev_dock_hidden = False
    prev_dnd = False
    if raw_prev is None:
        pass
    elif isinstance(raw_prev, dict):
        pp = raw_prev.get("power_profile")
        if pp is None or (isinstance(pp, str) and pp.strip()):
            prev_power = pp.strip() if isinstance(pp, str) else None
        elif pp == "":
            prev_power = None
        else:
            type_warnings.append(f"invalid 'previous.power_profile' ({type(pp).__name__})")
        for bkey, attr_default in (
            ("desktop_paused", False),
            ("dock_hidden", False),
            ("dnd", False),
        ):
            bv = raw_prev.get(bkey, attr_default)
            if not isinstance(bv, bool):
                type_warnings.append(f"invalid 'previous.{bkey}' ({type(bv).__name__})")
        prev_desktop_paused = raw_prev.get("desktop_paused") is True
        prev_dock_hidden = raw_prev.get("dock_hidden") is True
        prev_dnd = raw_prev.get("dnd") is True
    else:
        type_warnings.append(f"invalid 'previous' type ({type(raw_prev).__name__})")

    normalized: dict[str, Any] = {
        "active": active_val,
        "mode": mode,
        "started_at": _opt_str("started_at"),
        "owner_pid": _opt_pid("owner_pid"),
        "owner_start_time": _opt_int("owner_start_time"),
        "owner_exe": _opt_str("owner_exe"),
        "boot_id": _opt_str("boot_id") or "",
        "profile": profile,
        "keep_bridge": _opt_bool("keep_bridge", False),
        "hud": _opt_bool("hud", False),
        "previous": {
            "desktop_paused": prev_desktop_paused,
            "dock_hidden": prev_dock_hidden,
            "dnd": prev_dnd,
            "power_profile": prev_power,
        },
        "inhibitor_pid": _opt_pid("inhibitor_pid"),
        "inhibitor_start_time": _opt_int("inhibitor_start_time"),
        "monitor_paused": _opt_bool("monitor_paused", True),
        "ollama_unloaded": _str_list("ollama_unloaded"),
        "skipped": _str_list("skipped"),
        "command": _str_list("command"),
    }

    warn_str = (
        f"Corrupt or malformed fields in state file: {', '.join(type_warnings)}"
        if type_warnings
        else None
    )
    return normalized, warn_str


def inspect_state_file(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Safely read `path` via `O_RDONLY | O_NOFOLLOW` + UID/regular-file check.

    Returns `(normalized_state_or_None, corruption_or_security_error_or_None)`.
    - Missing file (`FileNotFoundError`) -> `(None, None)` (cleanly inactive).
    - Symlink, wrong owner UID, non-regular file, invalid UTF-8/JSON, or bad schema -> `(_, error_str)`.
    """
    try:
        lst = os.lstat(path)
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"Unable to stat state file {path}: {exc}"

    if stat.S_ISLNK(lst.st_mode):
        return None, f"Refusing symlinked state file: {path}"
    if not stat.S_ISREG(lst.st_mode):
        return None, f"State path {path} is not a regular file"
    if hasattr(os, "getuid") and lst.st_uid != os.getuid():
        return None, f"State file {path} is owned by uid {lst.st_uid}, expected {os.getuid()}"

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"Unable to open state file {path}: {exc}"

    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            return None, f"Opened state descriptor {path} is not a regular file"
        if hasattr(os, "getuid") and fst.st_uid != os.getuid():
            return None, f"Opened state descriptor {path} is owned by uid {fst.st_uid}, expected {os.getuid()}"
        if fst.st_size > MAX_STATE_FILE_BYTES:
            return None, f"State file {path} exceeds maximum size ({fst.st_size} bytes)"

        chunks: list[bytes] = []
        total = 0
        while True:
            buf = os.read(fd, 65536)
            if not buf:
                break
            total += len(buf)
            if total > MAX_STATE_FILE_BYTES:
                return None, f"State file {path} exceeds maximum size while reading"
            chunks.append(buf)
        raw_bytes = b"".join(chunks)
    except OSError as exc:
        return None, f"Error reading state file {path}: {exc}"
    finally:
        try:
            os.close(fd)
        except OSError:
            pass

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, f"Corrupt UTF-8 in state file {path}: {exc}"

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"Corrupt JSON in state file {path}: {exc}"

    if not isinstance(parsed, dict):
        return None, f"Corrupt JSON root in {path}: expected object, got {type(parsed).__name__}"

    return _sanitize_state_dict(parsed)


def read_state_file(path: Path) -> dict[str, Any] | None:
    """Read and validate `juno-game-mode.json`, returning `None` if absent or fatally corrupt."""
    data, _err = inspect_state_file(path)
    return data


def is_game_mode_active(path: Path | None = None) -> bool:
    """Fast check used by `juno-monitor` and `juno-shell-ui` to see if Game Mode is active."""
    try:
        target = path or state_file_path()
    except RuntimeError:
        return False
    data, _err = inspect_state_file(target)
    return bool(data and data.get("active") is True)


def _read_boot_id() -> str:
    boot_id_file = Path("/proc/sys/kernel/random/boot_id")
    if boot_id_file.is_file():
        try:
            return boot_id_file.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            return ""
    return ""


def _read_proc_start_time(pid: int, proc_root: Path = Path("/proc")) -> int | None:
    """Read field 22 (`starttime` in clock ticks since boot) from `/proc/<pid>/stat`."""
    if not _is_strict_int(pid) or pid <= 1:
        return None
    stat_file = proc_root / str(pid) / "stat"
    try:
        raw = stat_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    rparen = raw.rfind(")")
    if rparen < 0:
        return None
    rest = raw[rparen + 2 :].split()
    # Field 3 (`state`) is rest[0], so field 22 (`starttime`) is rest[19].
    if len(rest) <= 19:
        return None
    try:
        val = int(rest[19])
        return val if val >= 0 else None
    except ValueError:
        return None


def _read_proc_cmdline_argv(pid: int, proc_root: Path = Path("/proc")) -> list[str] | None:
    """Read NUL-delimited `/proc/<pid>/cmdline` tokens. Returns `None` if missing or empty."""
    if not _is_strict_int(pid) or pid <= 1:
        return None
    cmd_file = proc_root / str(pid) / "cmdline"
    try:
        raw = cmd_file.read_bytes()
    except OSError:
        return None
    if not raw:
        return None
    parts = raw.split(b"\x00")
    if parts and parts[-1] == b"":
        parts = parts[:-1]
    argv = [p.decode("utf-8", errors="replace") for p in parts if p]
    return argv if argv else None


def _read_proc_exe_basename(pid: int, proc_root: Path = Path("/proc")) -> str | None:
    argv = _read_proc_cmdline_argv(pid, proc_root)
    if not argv or not argv[0]:
        return None
    return Path(argv[0]).name


def _matches_expected_owner_argv(argv: list[str], expected_exe: str | None) -> bool:
    if not argv or not argv[0]:
        return False
    exe_base = Path(argv[0]).name
    if expected_exe:
        return exe_base == expected_exe
    # Fallback if no owner_exe was recorded: must be Python / juno-game-mode running game_mode
    low = exe_base.lower()
    if low == "juno-game-mode" or low.startswith("python"):
        return True
    return any(Path(tok).name in ("game_mode.py", "juno-game-mode") for tok in argv[:4])


def _default_is_pid_alive(
    pid: int,
    expected_start_time: int | None = None,
    *,
    expected_exe: str | None = None,
    proc_root: Path | None = None,
) -> bool:
    """Return True iff `pid` is alive, same-UID, matches `expected_start_time`, and matches expected executable."""
    if not _is_strict_int(pid) or pid <= 1:
        return False

    use_proc = proc_root is not None or (sys.platform.startswith("linux") and Path("/proc").is_dir())
    if use_proc:
        root = proc_root if proc_root is not None else Path("/proc")
        proc_dir = root / str(pid)
        try:
            st = proc_dir.stat()
        except OSError:
            return False
        if proc_root is None and hasattr(os, "getuid") and st.st_uid != os.getuid():
            return False

        actual_start = _read_proc_start_time(pid, root)
        if actual_start is None:
            return False
        if expected_start_time is not None and actual_start != expected_start_time:
            return False

        argv = _read_proc_cmdline_argv(pid, root)
        if argv is None:
            return False
        if not _matches_expected_owner_argv(argv, expected_exe):
            return False

        if proc_root is not None:
            return True

    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError, OSError):
        return False
    return True


def write_state_file(path: Path, data: dict[str, Any]) -> None:
    """Atomically write state JSON via random `O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW` (`0o600`) temp file."""
    parent = path.parent
    _validate_runtime_dir(parent)
    if path.is_symlink():
        raise RuntimeError(f"Refusing to overwrite symlinked state path: {path}")

    payload = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp = parent / f".{path.name}.{secrets.token_hex(12)}.tmp"
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(tmp), flags, 0o600)
    try:
        view = memoryview(payload)
        written = 0
        while written < len(payload):
            written += os.write(fd, view[written:])
        try:
            os.fsync(fd)
        except OSError:
            pass
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    else:
        os.close(fd)

    try:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def remove_state_file(path: Path) -> tuple[bool, str]:
    """Remove `path`, logging and surfacing any `OSError` other than `FileNotFoundError`."""
    try:
        os.unlink(path)
        return True, ""
    except FileNotFoundError:
        return True, ""
    except OSError as exc:
        err_msg = f"Failed to unlink {path}: {exc}"
        print(f"[juno-game-mode] {err_msg}", file=sys.stderr)
        return False, err_msg


def _default_send_ipc(cmd: str) -> tuple[bool, str]:
    return send_command(cmd)


def _default_get_power_profile() -> str | None:
    if shutil.which("powerprofilesctl") is None:
        return None
    try:
        res = subprocess.run(
            ["powerprofilesctl", "get"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.5,
            check=False,
            env=sanitize_child_env(),
        )
        val = (res.stdout or "").strip().lower()
        return val if res.returncode == 0 and val else None
    except Exception:
        return None


def _default_set_power_profile(profile: str) -> bool:
    if shutil.which("powerprofilesctl") is None:
        return False
    try:
        res = subprocess.run(
            ["powerprofilesctl", "set", profile],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2.0,
            check=False,
            env=sanitize_child_env(),
        )
        return res.returncode == 0
    except Exception:
        return False


def _default_start_inhibitor(*, settle_sec: float = 0.05) -> int | None:
    """Spawn `systemd-inhibit` in its own session and confirm it stays alive after startup."""
    if shutil.which("systemd-inhibit") is None or not sys.platform.startswith("linux"):
        return None
    try:
        proc = subprocess.Popen(
            [
                "systemd-inhibit",
                "--what=idle:sleep",
                "--who=juno-game-mode",
                "--why=Juno Game Mode active",
                "--mode=block",
                "sleep",
                "infinity",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=sanitize_child_env(),
        )
        if settle_sec > 0:
            time.sleep(settle_sec)
        if proc.poll() is not None:
            try:
                proc.wait(timeout=0.1)
            except Exception:
                pass
            return None
        pid = int(proc.pid)
        argv = _read_proc_cmdline_argv(pid)
        if argv is None or Path(argv[0]).name != "systemd-inhibit":
            try:
                proc.terminate()
                proc.wait(timeout=0.2)
            except Exception:
                pass
            return None
        return pid
    except OSError:
        return None


def _default_stop_inhibitor(
    pid: int,
    expected_start_time: int | None = None,
    *,
    proc_root: Path | None = None,
    killpg_fn: Callable[[int, int], None] | None = None,
    kill_fn: Callable[[int, int], None] | None = None,
) -> bool:
    """Stop our `systemd-inhibit` process group ONLY if `/proc/<pid>/cmdline` and `stat` starttime match.

    Never matches generic `"sleep"` substrings and NEVER falls through to `killpg` / `kill`
    when `/proc/<pid>/cmdline` or `/proc/<pid>/stat` is missing or mismatched.
    """
    if not _is_strict_int(pid) or pid <= 1:
        return False
    if proc_root is None and not sys.platform.startswith("linux"):
        return False

    root = proc_root if proc_root is not None else Path("/proc")
    proc_dir = root / str(pid)
    try:
        st = proc_dir.stat()
    except OSError:
        return False
    if proc_root is None and hasattr(os, "getuid") and st.st_uid != os.getuid():
        return False

    argv = _read_proc_cmdline_argv(pid, root)
    if not argv or not argv[0]:
        return False
    if Path(argv[0]).name != "systemd-inhibit":
        return False

    actual_start = _read_proc_start_time(pid, root)
    if actual_start is None:
        return False
    if expected_start_time is not None and actual_start != expected_start_time:
        return False

    kpg = killpg_fn if killpg_fn is not None else getattr(os, "killpg", None)
    kl = kill_fn if kill_fn is not None else os.kill

    try:
        if kpg is not None:
            try:
                kpg(pid, signal.SIGTERM)
                return True
            except OSError:
                pass
        kl(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def _call_stop_inhibitor(
    stop_fn: Callable[..., bool],
    pid: int,
    expected_start_time: int | None,
) -> bool:
    """Invoke `stop_fn(pid, expected_start_time)` if supported, falling back to 1-arg test doubles."""
    try:
        sig = inspect.signature(stop_fn)
        pos_params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        if has_varargs or len(pos_params) >= 2:
            return bool(stop_fn(pid, expected_start_time))
    except (TypeError, ValueError):
        pass
    return bool(stop_fn(pid))


def _default_unload_ollama(
    base_url: str = OLLAMA_BASE_URL,
    *,
    max_budget_sec: float = OLLAMA_TOTAL_BUDGET_SEC,
    clock_fn: Callable[[], float] = time.monotonic,
    opener: Any = None,
) -> list[str]:
    """Unload loaded Ollama models via `keep_alive: 0` on loopback within a strict `2.5s` total deadline.

    Uses `ProxyHandler({})` so `http_proxy` / `HTTP_PROXY` never hijack local `127.0.0.1:11434` calls.
    """
    unloaded: list[str] = []
    deadline = clock_fn() + max(0.05, float(max_budget_sec))
    rem = deadline - clock_fn()
    if rem <= 0.0:
        return unloaded

    url_opener = (
        opener
        if opener is not None
        else urllib.request.build_opener(urllib.request.ProxyHandler({}))
    )

    try:
        req = urllib.request.Request(f"{base_url.rstrip('/')}/api/ps", method="GET")
        with url_opener.open(req, timeout=min(0.6, rem)) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return unloaded

    models = payload.get("models", []) if isinstance(payload, dict) else []
    if not isinstance(models, list):
        return unloaded

    for item in models:
        rem = deadline - clock_fn()
        if rem <= 0.02:
            break
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if not name:
            continue
        body = json.dumps({"model": name, "keep_alive": 0}).encode("utf-8")
        post = urllib.request.Request(
            f"{base_url.rstrip('/')}/api/generate",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with url_opener.open(post, timeout=min(1.2, rem)):
                unloaded.append(name)
        except Exception:
            continue
    return unloaded


def is_juno_monitor_cmdline(
    argv: list[str] | None,
    *,
    expected_script: Path = MONITOR_SCRIPT_PATH,
    exe_target: Path | None = None,
) -> bool:
    """Return True ONLY when `argv` is a Python interpreter directly executing `juno_monitor.py`.

    Rejects editors (`vim juno_monitor.py`), test runners (`python3 -m pytest ...`), `-c` snippets,
    short-lived `--dry-run` / `--check-deps` invocations, and any script at a different path.
    """
    if not argv or len(argv) < 2 or not argv[0]:
        return False

    argv0_name = Path(argv[0]).name.lower()
    if not (argv0_name == "python" or argv0_name.startswith("python3")):
        return False

    if exe_target is not None:
        exe_name = exe_target.name.lower()
        if not (exe_name == "python" or exe_name.startswith("python3")):
            return False

    # Walk leading Python interpreter flags to locate the exact target script token
    idx = 1
    script_token: str | None = None
    while idx < len(argv):
        tok = argv[idx]
        if not tok:
            idx += 1
            continue
        if tok in ("-m", "-c", "-") or tok.startswith("-m") or tok.startswith("-c"):
            return False
        if tok in _PYTHON_NOARG_FLAGS:
            idx += 1
            continue
        if tok in _PYTHON_ARG_FLAGS:
            idx += 2
            continue
        if (tok.startswith("-X") or tok.startswith("-W")) and len(tok) > 2:
            idx += 1
            continue
        if tok.startswith("-"):
            return False
        script_token = tok
        break

    if not script_token:
        return False

    # Do not send SIGUSR1 to one-shot `--dry-run` / `--check-deps` CLI invocations before handler setup
    trailing_args = argv[idx + 1 :]
    if "--dry-run" in trailing_args or "--check-deps" in trailing_args:
        return False

    try:
        cand_resolved = Path(script_token).resolve()
        exp_resolved = expected_script.resolve()
    except OSError:
        return False
    return cand_resolved == exp_resolved


def _default_signal_monitors(
    pause: bool,
    *,
    proc_root: Path | None = None,
    expected_script: Path = MONITOR_SCRIPT_PATH,
    kill_fn: Callable[[int, int], None] | None = None,
) -> int:
    """Safely signal running user-owned `juno_monitor.py` GUI processes without risking unrelated apps."""
    if proc_root is None and (not sys.platform.startswith("linux") or not hasattr(signal, "SIGUSR1")):
        return 0
    sig = getattr(signal, "SIGUSR1", 10) if pause else getattr(signal, "SIGUSR2", 12)
    my_uid = os.getuid() if hasattr(os, "getuid") else -1
    my_pid = os.getpid()
    root = proc_root if proc_root is not None else Path("/proc")
    if not root.is_dir():
        return 0
    kl = kill_fn if kill_fn is not None else os.kill

    signaled = 0
    for entry in root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid <= 1 or pid == my_pid:
            continue
        try:
            if proc_root is None and my_uid >= 0 and entry.stat().st_uid != my_uid:
                continue
            argv = _read_proc_cmdline_argv(pid, root)
            if argv is None:
                continue
            exe_link = entry / "exe"
            exe_target: Path | None = None
            if exe_link.exists():
                try:
                    exe_target = exe_link.resolve()
                except OSError:
                    exe_target = None
            if is_juno_monitor_cmdline(argv, expected_script=expected_script, exe_target=exe_target):
                kl(pid, sig)
                signaled += 1
        except OSError:
            continue
    return signaled


def _default_which(name: str) -> str | None:
    return shutil.which(name)


def _default_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class SystemOps:
    """Injectable OS operations for deterministic unit testing."""

    send_ipc: Callable[[str], tuple[bool, str]] = _default_send_ipc
    get_power_profile: Callable[[], str | None] = _default_get_power_profile
    set_power_profile: Callable[[str], bool] = _default_set_power_profile
    start_inhibitor: Callable[[], int | None] = _default_start_inhibitor
    stop_inhibitor: Callable[..., bool] = _default_stop_inhibitor
    unload_ollama: Callable[[], list[str]] = _default_unload_ollama
    signal_monitors: Callable[[bool], int] = _default_signal_monitors
    which: Callable[[str], str | None] = _default_which
    now_iso: Callable[[], str] = _default_now_iso
    detect_profile: Callable[[], str] = field(default=detect_hardware_profile)
    read_pid_start_time: Callable[[int], int | None] = _read_proc_start_time


def enter_game_mode(
    *,
    mode: str = "manual",
    keep_bridge: bool = False,
    hud: bool = False,
    dry_run: bool = False,
    command: list[str] | None = None,
    owner_pid: int | None = None,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
) -> dict[str, Any]:
    """Enter Juno Game Mode cleanly and reversibly (serialized with `flock`, idempotent if active)."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    norm_mode = "run" if (mode == "run" or owner_pid is not None) else "manual"
    profile = op.detect_profile()
    caps = profile_capabilities(profile)
    skipped = list(caps["skipped"])

    planned_actions = ["shell:game-mode-enter", "monitor:pause"]
    if caps["sleep_inhibit"]:
        planned_actions.append("systemd-inhibit:start")
    if caps["power_profile"]:
        planned_actions.append("powerprofilesctl:performance")
    if caps["ollama_unload"]:
        planned_actions.append("ollama:unload-idle")

    if dry_run:
        existing_dry, _ = inspect_state_file(target)
        if existing_dry and existing_dry.get("active") is True:
            return {
                "ok": True,
                "active": True,
                "already_active": True,
                "dry_run": True,
                "mode": existing_dry.get("mode", norm_mode),
                "profile": existing_dry.get("profile", profile),
                "state_path": str(target),
                "state": existing_dry,
                "skipped": existing_dry.get("skipped", skipped),
            }
        return {
            "ok": True,
            "active": False,
            "already_active": False,
            "dry_run": True,
            "mode": norm_mode,
            "profile": profile,
            "keep_bridge": keep_bridge,
            "hud": hud,
            "state_path": str(target),
            "planned_actions": planned_actions,
            "skipped": skipped,
        }

    with game_mode_lock(target):
        existing, corrupt_err = inspect_state_file(target)
        if existing and existing.get("active") is True and corrupt_err is None:
            return {
                "ok": True,
                "active": True,
                "already_active": True,
                "dry_run": False,
                "mode": existing.get("mode", norm_mode),
                "profile": existing.get("profile", profile),
                "state_path": str(target),
                "state": existing,
                "skipped": existing.get("skipped", skipped),
            }

        prev_power: str | None = op.get_power_profile() if caps["power_profile"] else None
        if caps["power_profile"] and prev_power is None and "powerprofilesctl" not in skipped:
            skipped.append("powerprofilesctl (unavailable)")

        if norm_mode == "run":
            effective_owner_pid: int | None = int(owner_pid) if owner_pid is not None else os.getpid()
            owner_start_time: int | None = op.read_pid_start_time(effective_owner_pid)
            owner_exe: str | None = _read_proc_exe_basename(effective_owner_pid) or Path(sys.executable).name
        else:
            effective_owner_pid = None
            owner_start_time = None
            owner_exe = None

        boot_id = _read_boot_id()

        state: dict[str, Any] = {
            "active": True,
            "mode": norm_mode,
            "started_at": op.now_iso(),
            "owner_pid": effective_owner_pid,
            "owner_start_time": owner_start_time,
            "owner_exe": owner_exe,
            "boot_id": boot_id,
            "profile": profile,
            "keep_bridge": bool(keep_bridge),
            "hud": bool(hud),
            "previous": {
                "desktop_paused": False,
                "dock_hidden": False,
                "dnd": False,
                "power_profile": prev_power,
            },
            "inhibitor_pid": None,
            "inhibitor_start_time": None,
            "monitor_paused": True,
            "ollama_unloaded": [],
            "skipped": list(skipped),
            "command": list(command or []),
        }

        # 1. Persist initial state BEFORE mutating power profile or spawning sleep inhibitor
        write_state_file(target, state)

        power_changed = False
        inhibitor_pid: int | None = None
        inhibitor_start_time: int | None = None
        unloaded_models: list[str] = []
        try:
            if caps["power_profile"] and prev_power is not None:
                power_changed = bool(op.set_power_profile("performance"))
                if not power_changed:
                    state["previous"]["power_profile"] = None

            if caps["sleep_inhibit"]:
                inhibitor_pid = op.start_inhibitor()
                if inhibitor_pid is None:
                    if "systemd-inhibit" not in skipped:
                        skipped.append("systemd-inhibit (unavailable)")
                else:
                    inhibitor_start_time = op.read_pid_start_time(inhibitor_pid)
                state["inhibitor_pid"] = inhibitor_pid
                state["inhibitor_start_time"] = inhibitor_start_time

            if caps["ollama_unload"]:
                unloaded_models = op.unload_ollama()
                state["ollama_unloaded"] = unloaded_models

            state["skipped"] = skipped
            write_state_file(target, state)
        except BaseException:
            if inhibitor_pid is not None and inhibitor_pid > 1:
                try:
                    _call_stop_inhibitor(op.stop_inhibitor, inhibitor_pid, inhibitor_start_time)
                except BaseException:
                    pass
            if power_changed and prev_power is not None:
                try:
                    op.set_power_profile(prev_power)
                except BaseException:
                    pass
            remove_state_file(target)
            raise

        ipc_ok, ipc_err = op.send_ipc("game-mode-enter")
        monitors_signaled = op.signal_monitors(True)

        return {
            "ok": True,
            "active": True,
            "already_active": False,
            "dry_run": False,
            "mode": norm_mode,
            "profile": profile,
            "state_path": str(target),
            "state": state,
            "ipc_ok": ipc_ok,
            "ipc_error": ipc_err,
            "monitors_signaled": monitors_signaled,
            "skipped": skipped,
        }


def exit_game_mode(
    *,
    dry_run: bool = False,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
) -> dict[str, Any]:
    """Exit Juno Game Mode and restore all saved settings (serialized with `flock`, cleans corrupt state)."""
    op = ops or SystemOps()
    target = state_path or state_file_path()

    if dry_run:
        existing_dry, corrupt_dry = inspect_state_file(target)
        if not existing_dry or existing_dry.get("active") is not True:
            return {
                "ok": True,
                "active": False,
                "already_inactive": corrupt_dry is None,
                "corrupt": corrupt_dry is not None,
                "warnings": [corrupt_dry] if corrupt_dry else [],
                "dry_run": True,
                "state_path": str(target),
                "unlink_error": "",
            }
        prev_dry = existing_dry.get("previous") if isinstance(existing_dry.get("previous"), dict) else {}
        prev_power_dry = prev_dry.get("power_profile")
        inh_dry = existing_dry.get("inhibitor_pid")
        planned_actions = ["shell:game-mode-exit", "monitor:resume", "state:remove"]
        if _is_strict_int(inh_dry) and inh_dry > 1:
            planned_actions.append(f"systemd-inhibit:stop({inh_dry})")
        if isinstance(prev_power_dry, str) and prev_power_dry:
            planned_actions.append(f"powerprofilesctl:restore({prev_power_dry})")
        return {
            "ok": True,
            "active": True,
            "already_inactive": False,
            "dry_run": True,
            "state_path": str(target),
            "planned_actions": planned_actions,
            "warnings": [corrupt_dry] if corrupt_dry else [],
        }

    with game_mode_lock(target):
        existing, corrupt_err = inspect_state_file(target)
        warnings: list[str] = []
        if corrupt_err:
            warnings.append(corrupt_err)
            print(f"[juno-game-mode] Warning: {corrupt_err}", file=sys.stderr)

        if not existing or existing.get("active") is not True:
            unlink_ok, unlink_err = remove_state_file(target)
            if not unlink_ok and unlink_err:
                warnings.append(unlink_err)
            if corrupt_err:
                op.send_ipc("game-mode-exit")
                op.signal_monitors(False)
            return {
                "ok": unlink_ok,
                "active": False,
                "already_inactive": corrupt_err is None,
                "corrupt_cleaned": corrupt_err is not None and unlink_ok,
                "dry_run": False,
                "state_path": str(target),
                "unlink_ok": unlink_ok,
                "unlink_error": unlink_err,
                "warnings": warnings,
            }

        prev = existing.get("previous") if isinstance(existing.get("previous"), dict) else {}
        prev_power = prev.get("power_profile")
        inhibitor_pid = existing.get("inhibitor_pid")
        inhibitor_start_time = existing.get("inhibitor_start_time")

        power_needed = isinstance(prev_power, str) and bool(prev_power)
        power_restored = False
        if power_needed:
            power_restored = bool(op.set_power_profile(prev_power))
            if not power_restored:
                pwarn = f"Failed to restore previous power profile {prev_power!r}"
                warnings.append(pwarn)
                print(f"[juno-game-mode] Warning: {pwarn}", file=sys.stderr)

        inhibitor_stopped = False
        if _is_strict_int(inhibitor_pid) and inhibitor_pid > 1:
            inhibitor_stopped = _call_stop_inhibitor(
                op.stop_inhibitor, inhibitor_pid, inhibitor_start_time
            )

        unlink_ok, unlink_err = remove_state_file(target)
        if not unlink_ok and unlink_err:
            warnings.append(unlink_err)

        ipc_ok, ipc_err = op.send_ipc("game-mode-exit")
        monitors_signaled = op.signal_monitors(False)

        overall_ok = bool(unlink_ok and (power_restored or not power_needed))
        return {
            "ok": overall_ok,
            "active": False,
            "already_inactive": False,
            "dry_run": False,
            "state_path": str(target),
            "power_restored": power_restored,
            "restored_power_profile": prev_power if power_restored else None,
            "inhibitor_stopped": inhibitor_stopped,
            "unlink_ok": unlink_ok,
            "unlink_error": unlink_err,
            "ipc_ok": ipc_ok,
            "ipc_error": ipc_err,
            "monitors_signaled": monitors_signaled,
            "warnings": warnings,
        }


def recover_stale_game_mode(
    *,
    dry_run: bool = False,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
    pid_alive_fn: Callable[..., bool] | None = None,
) -> dict[str, Any]:
    """Recover leftover `juno-game-mode.json` ONLY when corrupt, rebooted, or `mode == 'run'` owner died.

    Intentional `"manual"` sessions (`juno-game-mode on` / Control Panel toggle) have `owner_pid=None`
    and survive shell restarts untouched.
    """
    op = ops or SystemOps()
    target = state_path or state_file_path()

    def _evaluate() -> dict[str, Any]:
        existing, corrupt_err = inspect_state_file(target)

        if corrupt_err is not None and existing is None:
            exit_res = exit_game_mode(dry_run=dry_run, state_path=target, ops=op)
            return {
                "ok": bool(exit_res.get("ok", False)),
                "recovered": not dry_run,
                "dry_run": dry_run,
                "corrupt": True,
                "reason": "corrupt_state_file",
                "error": corrupt_err,
                "state_path": str(target),
                "exit_result": exit_res,
            }

        if not existing or existing.get("active") is not True:
            if corrupt_err is not None:
                exit_res = exit_game_mode(dry_run=dry_run, state_path=target, ops=op)
                return {
                    "ok": bool(exit_res.get("ok", False)),
                    "recovered": not dry_run,
                    "dry_run": dry_run,
                    "corrupt": True,
                    "reason": "corrupt_state_file",
                    "error": corrupt_err,
                    "state_path": str(target),
                    "exit_result": exit_res,
                }
            return {
                "ok": True,
                "recovered": False,
                "reason": "inactive",
                "state_path": str(target),
            }

        saved_boot = str(existing.get("boot_id") or "").strip()
        cur_boot = _read_boot_id()
        boot_mismatch = bool(saved_boot and cur_boot and saved_boot != cur_boot)

        mode = existing.get("mode", "manual")
        owner_pid = existing.get("owner_pid")
        owner_start_time = existing.get("owner_start_time")
        owner_exe = existing.get("owner_exe")

        # Manual Game Mode (`on` / Control Panel toggle) has no single owner process and MUST survive shell restarts
        if not boot_mismatch and (mode == "manual" or owner_pid is None):
            return {
                "ok": True,
                "recovered": False,
                "reason": "manual_mode",
                "mode": "manual",
                "owner_pid": None,
                "state_path": str(target),
            }

        owner_alive = False
        if not boot_mismatch and _is_strict_int(owner_pid) and owner_pid > 1 and owner_pid != os.getpid():
            if pid_alive_fn is None:
                owner_alive = _default_is_pid_alive(
                    owner_pid,
                    owner_start_time,
                    expected_exe=owner_exe,
                )
            else:
                try:
                    sig = inspect.signature(pid_alive_fn)
                    pos = [
                        p
                        for p in sig.parameters.values()
                        if p.kind
                        in (
                            inspect.Parameter.POSITIONAL_ONLY,
                            inspect.Parameter.POSITIONAL_OR_KEYWORD,
                        )
                    ]
                    varargs = any(
                        p.kind == inspect.Parameter.VAR_POSITIONAL
                        for p in sig.parameters.values()
                    )
                    if varargs or len(pos) >= 2:
                        owner_alive = bool(pid_alive_fn(owner_pid, owner_start_time))
                    else:
                        owner_alive = bool(pid_alive_fn(owner_pid))
                except (TypeError, ValueError):
                    owner_alive = bool(pid_alive_fn(owner_pid))

        if owner_alive:
            return {
                "ok": True,
                "recovered": False,
                "reason": "owner_alive",
                "mode": mode,
                "owner_pid": owner_pid,
                "state_path": str(target),
            }

        exit_res = exit_game_mode(dry_run=dry_run, state_path=target, ops=op)
        return {
            "ok": bool(exit_res.get("ok", True)),
            "recovered": not dry_run,
            "dry_run": dry_run,
            "reason": "boot_mismatch" if boot_mismatch else "dead_owner_pid",
            "mode": mode,
            "owner_pid": owner_pid,
            "state_path": str(target),
            "exit_result": exit_res,
        }

    if dry_run:
        return _evaluate()
    with game_mode_lock(target):
        return _evaluate()


recover_game_mode = recover_stale_game_mode


def toggle_game_mode(
    *,
    keep_bridge: bool = False,
    hud: bool = False,
    dry_run: bool = False,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
) -> dict[str, Any]:
    """Atomically toggle manual Juno Game Mode on/off under `game_mode_lock` (for `Super+Shift+G`)."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    if dry_run:
        existing, _ = inspect_state_file(target)
        if existing and existing.get("active") is True:
            return exit_game_mode(dry_run=True, state_path=target, ops=op)
        return enter_game_mode(
            mode="manual", keep_bridge=keep_bridge, hud=hud, dry_run=True, state_path=target, ops=op
        )
    with game_mode_lock(target):
        existing, _ = inspect_state_file(target)
        if existing and existing.get("active") is True:
            return exit_game_mode(dry_run=False, state_path=target, ops=op)
        return enter_game_mode(
            mode="manual", keep_bridge=keep_bridge, hud=hud, dry_run=False, state_path=target, ops=op
        )


def get_game_mode_status(
    *,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
) -> dict[str, Any]:
    """Return type-safe structured status of Game Mode, surfacing state corruption warnings cleanly."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    profile = op.detect_profile()
    caps = profile_capabilities(profile)
    existing, corrupt_err = inspect_state_file(target)
    active = bool(existing and existing.get("active") is True)
    prev_dict = existing.get("previous") if (active and existing and isinstance(existing.get("previous"), dict)) else {}
    return {
        "active": active,
        "mode": existing.get("mode", "manual") if active and existing else None,
        "profile": existing.get("profile", profile) if active and existing else profile,
        "state_path": str(target),
        "started_at": existing.get("started_at") if active and existing else None,
        "owner_pid": existing.get("owner_pid") if active and existing else None,
        "keep_bridge": bool(existing.get("keep_bridge", False)) if active and existing else False,
        "hud": bool(existing.get("hud", False)) if active and existing else False,
        "inhibitor_pid": existing.get("inhibitor_pid") if active and existing else None,
        "previous_power_profile": prev_dict.get("power_profile") if active else None,
        "ollama_unloaded": list(existing.get("ollama_unloaded", [])) if active and existing else [],
        "skipped": list(existing.get("skipped", caps["skipped"])) if active and existing else list(caps["skipped"]),
        "command": list(existing.get("command", [])) if active and existing else [],
        "corrupt": corrupt_err is not None,
        "warning": corrupt_err,
    }


def build_run_invocation(
    cmd: list[str],
    *,
    profile: str,
    hud: bool = False,
    base_env: dict[str, str] | None = None,
    which_fn: Callable[[str], str | None] = _default_which,
) -> tuple[list[str], dict[str, str], list[str]]:
    """Resolve wrapped command argv, child env, and skipped wrappers for `run <cmd...>`."""
    if not cmd:
        raise ValueError("`run` requires a command to execute")
    caps = profile_capabilities(profile)
    env = sanitize_child_env(base_env)
    if hud:
        env["MANGOHUD"] = "1"
    argv = list(cmd)
    skipped: list[str] = []
    if caps["gamemoderun"]:
        gm = which_fn("gamemoderun")
        if gm:
            argv = [gm, *argv]
        else:
            skipped.append("gamemoderun (not installed)")
    else:
        skipped.append("gamemoderun (skipped on profile)")
    return argv, env, skipped


def _terminate_child_process_group(proc: subprocess.Popen[Any]) -> None:
    """Terminate the entire process group of a `start_new_session=True` game child."""
    if proc.poll() is not None:
        return
    if hasattr(os, "killpg"):
        try:
            pgid = os.getpgid(proc.pid) if hasattr(os, "getpgid") else proc.pid
        except OSError:
            pgid = proc.pid
        try:
            os.killpg(pgid, signal.SIGTERM)
        except OSError:
            try:
                proc.terminate()
            except OSError:
                return
        try:
            proc.wait(timeout=1.5)
            return
        except subprocess.TimeoutExpired:
            sigkill = getattr(signal, "SIGKILL", signal.SIGTERM)
            try:
                os.killpg(pgid, sigkill)
            except OSError:
                try:
                    proc.kill()
                except OSError:
                    pass
    else:
        try:
            proc.terminate()
        except OSError:
            pass


def _normalize_child_return_code(rc: int) -> int:
    """Convert Python subprocess negative signal exit codes (`-SIG`) to POSIX `128 + SIG`."""
    code = int(rc)
    if code < 0:
        return 128 + abs(code)
    return code


def run_with_game_mode(
    cmd: list[str],
    *,
    keep_bridge: bool = False,
    hud: bool = False,
    dry_run: bool = False,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
    runner: Callable[[list[str], dict[str, str]], int] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run `<cmd...>` inside crash-safe Game Mode with SIGINT/SIGTERM/SIGHUP/SIGQUIT/EXIT restoration."""
    op = ops or SystemOps()
    profile = op.detect_profile()
    argv, child_env, run_skipped = build_run_invocation(
        cmd, profile=profile, hud=hud, which_fn=op.which
    )

    if dry_run:
        enter_res = enter_game_mode(
            mode="run",
            keep_bridge=keep_bridge,
            hud=hud,
            dry_run=True,
            command=cmd,
            owner_pid=os.getpid(),
            state_path=state_path,
            ops=op,
        )
        return 0, {
            "dry_run": True,
            "profile": profile,
            "argv": argv,
            "hud": hud,
            "keep_bridge": keep_bridge,
            "enter_plan": enter_res,
            "run_skipped": run_skipped,
        }

    enter_res = enter_game_mode(
        mode="run",
        keep_bridge=keep_bridge,
        hud=hud,
        dry_run=False,
        command=cmd,
        owner_pid=os.getpid(),
        state_path=state_path,
        ops=op,
    )
    entered_here = not enter_res.get("already_active", False)
    cleaned = {"done": False}
    child_proc: dict[str, subprocess.Popen[Any] | None] = {"proc": None}
    caught_sig: dict[str, int | None] = {"num": None}

    def cleanup() -> None:
        if cleaned["done"]:
            return
        cleaned["done"] = True
        if entered_here:
            exit_game_mode(dry_run=False, state_path=state_path, ops=op)

    atexit.register(cleanup)
    prev_handlers: dict[int, Any] = {}

    def _on_signal(signum: int, _frame: Any) -> None:
        caught_sig["num"] = signum
        proc = child_proc["proc"]
        if proc is not None and proc.poll() is None:
            _terminate_child_process_group(proc)
        cleanup()
        raise KeyboardInterrupt(f"signal {signum}")

    for sig_name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                prev_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _on_signal)
            except (ValueError, OSError):
                pass

    exit_code = 1
    try:
        if runner is not None:
            raw_rc = int(runner(argv, child_env))
            exit_code = _normalize_child_return_code(raw_rc)
        else:
            proc = subprocess.Popen(argv, env=child_env, start_new_session=True)
            child_proc["proc"] = proc
            raw_rc = int(proc.wait())
            exit_code = _normalize_child_return_code(raw_rc)
    except KeyboardInterrupt:
        proc = child_proc["proc"]
        if proc is not None and proc.poll() is None:
            _terminate_child_process_group(proc)
        sig_num = caught_sig["num"]
        exit_code = (128 + sig_num) if sig_num else 130
    except FileNotFoundError:
        print(f"[juno-game-mode] Command not found: {argv[0]}", file=sys.stderr)
        exit_code = 127
    except PermissionError as exc:
        print(f"[juno-game-mode] Permission denied launching {argv[0]}: {exc}", file=sys.stderr)
        exit_code = 126
    except OSError as exc:
        print(f"[juno-game-mode] Failed to launch {argv[0]}: {exc}", file=sys.stderr)
        exit_code = 127 if exc.errno == errno.ENOENT else 126
    finally:
        for sig, old_handler in prev_handlers.items():
            if old_handler is None:
                continue
            try:
                signal.signal(sig, old_handler)
            except (TypeError, ValueError, OSError):
                pass
        try:
            cleanup()
        finally:
            try:
                atexit.unregister(cleanup)
            except Exception:
                pass

    return exit_code, {
        "dry_run": False,
        "profile": profile,
        "argv": argv,
        "exit_code": exit_code,
        "restored": entered_here,
        "run_skipped": run_skipped,
    }


def _format_human_status(st: dict[str, Any]) -> str:
    state_lbl = "ACTIVE" if st.get("active") else "INACTIVE"
    lines = [
        f"Juno Game Mode: {state_lbl}",
        f"  Profile:      {st.get('profile', 'full_victus')}",
        f"  State file:   {st.get('state_path', '')}",
    ]
    if st.get("corrupt") or st.get("warning"):
        lines.append(f"  Warning:      {st.get('warning') or 'Corrupt state file detected'}")
    if st.get("active"):
        lines.append(f"  Mode:         {st.get('mode') or 'manual'}")
        lines.append(f"  Started:      {st.get('started_at') or 'unknown'}")
        lines.append(f"  HUD:          {'MANGOHUD=1' if st.get('hud') else 'off'}")
        lines.append(f"  Keep bridge:  {'yes' if st.get('keep_bridge') else 'no'}")
        if st.get("inhibitor_pid"):
            lines.append(f"  Inhibitor:    PID {st['inhibitor_pid']}")
        if st.get("previous_power_profile"):
            lines.append(f"  Power saved:  {st['previous_power_profile']} -> performance")
        ollama_list = st.get("ollama_unloaded")
        if isinstance(ollama_list, list) and ollama_list:
            lines.append(f"  Ollama freed: {', '.join(str(x) for x in ollama_list)}")
        cmd_list = st.get("command")
        if isinstance(cmd_list, list) and cmd_list:
            lines.append(f"  Command:      {' '.join(str(x) for x in cmd_list)}")
    skipped_raw = st.get("skipped")
    skipped = [str(x) for x in skipped_raw] if isinstance(skipped_raw, list) else []
    lines.append(f"  Skipped:      {', '.join(skipped) if skipped else 'none'}")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="juno-game-mode",
        description="Juno OS Stage A Game Mode — reversible shell quiet & hardware-guarded performance mode",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_on = sub.add_parser("on", help="Enter Juno Game Mode")
    p_on.add_argument("--keep-bridge", action="store_true", help="Keep juno-bridge daemon active")
    p_on.add_argument("--hud", action="store_true", help="Enable MangoHud flag (MANGOHUD=1)")
    p_on.add_argument("--dry-run", action="store_true", help="Print planned actions without executing")
    p_on.add_argument("--json", action="store_true", help="Output JSON")

    p_off = sub.add_parser("off", help="Exit Juno Game Mode and restore saved state")
    p_off.add_argument("--dry-run", action="store_true", help="Print planned restore actions without executing")
    p_off.add_argument("--json", action="store_true", help="Output JSON")

    p_tog = sub.add_parser("toggle", help="Toggle Juno Game Mode on/off (Super+Shift+G)")
    p_tog.add_argument("--keep-bridge", action="store_true", help="Keep juno-bridge daemon active")
    p_tog.add_argument("--hud", action="store_true", help="Enable MangoHud flag (MANGOHUD=1)")
    p_tog.add_argument("--dry-run", action="store_true", help="Preview toggle action without executing")
    p_tog.add_argument("--json", action="store_true", help="Output JSON")

    p_st = sub.add_parser("status", help="Show Juno Game Mode status")
    p_st.add_argument("--json", action="store_true", help="Output JSON")

    p_rec = sub.add_parser("recover", help="Recover stale Game Mode state if `run` owner_pid is dead")
    p_rec.add_argument("--dry-run", action="store_true", help="Preview recovery without modifying state")
    p_rec.add_argument("--json", action="store_true", help="Output JSON")

    p_run = sub.add_parser("run", help="Launch a game command wrapped in crash-safe Game Mode")
    p_run.add_argument("--keep-bridge", action="store_true", help="Keep juno-bridge daemon active")
    p_run.add_argument("--hud", action="store_true", help="Export MANGOHUD=1 for the launched game")
    p_run.add_argument("--dry-run", action="store_true", help="Print wrapped command & plan without running")
    p_run.add_argument("--json", action="store_true", help="Output JSON (for --dry-run)")
    p_run.add_argument("cmd", nargs=argparse.REMAINDER, help="Command and arguments to launch")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.subcommand == "on":
            res = enter_game_mode(
                mode="manual",
                keep_bridge=args.keep_bridge,
                hud=args.hud,
                dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps(res, indent=2))
            elif args.dry_run:
                print(
                    f"[DRY-RUN] Would enter Juno Game Mode (profile={res['profile']}, "
                    f"actions={', '.join(res.get('planned_actions', []))}, "
                    f"skipped={', '.join(res['skipped']) or 'none'})"
                )
            elif res.get("already_active"):
                print(f"Juno Game Mode is already active (profile={res['profile']}).")
            else:
                print(f"Juno Game Mode enabled (profile={res['profile']}).")
            return 0 if res.get("ok", True) else 1

        if args.subcommand == "off":
            res = exit_game_mode(dry_run=args.dry_run)
            if args.json:
                print(json.dumps(res, indent=2))
            elif args.dry_run:
                if res.get("already_inactive"):
                    print("[DRY-RUN] Juno Game Mode is not active; nothing to restore.")
                else:
                    print(
                        f"[DRY-RUN] Would exit Juno Game Mode "
                        f"(actions={', '.join(res.get('planned_actions', []))})"
                    )
            elif res.get("corrupt_cleaned"):
                print("Cleaned up corrupt Juno Game Mode state file.")
            elif res.get("already_inactive"):
                print("Juno Game Mode is already inactive.")
            elif res.get("ok", False):
                print("Juno Game Mode disabled; desktop and settings restored.")
            else:
                print(
                    "[juno-game-mode] Exited with warnings; one or more settings could not be restored.",
                    file=sys.stderr,
                )
            return 0 if res.get("ok", False) else 1

        if args.subcommand == "toggle":
            res = toggle_game_mode(
                keep_bridge=args.keep_bridge,
                hud=args.hud,
                dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps(res, indent=2))
            elif args.dry_run:
                print(f"[DRY-RUN] Would toggle Juno Game Mode (currently active={not res.get('active', False)})")
            elif res.get("active"):
                print(f"Juno Game Mode enabled (profile={res.get('profile')}).")
            else:
                print("Juno Game Mode disabled; desktop and settings restored.")
            return 0 if res.get("ok", False) else 1

        if args.subcommand == "status":
            st = get_game_mode_status()
            if st.get("corrupt") and st.get("warning") and not args.json:
                print(f"[juno-game-mode] Warning: {st['warning']}", file=sys.stderr)
            if args.json:
                print(json.dumps(st, indent=2))
            else:
                print(_format_human_status(st))
            return 0

        if args.subcommand == "recover":
            rec = recover_stale_game_mode(dry_run=args.dry_run)
            if args.json:
                print(json.dumps(rec, indent=2))
            elif rec.get("recovered"):
                print(
                    f"Recovered Juno Game Mode state (reason={rec.get('reason')}, owner_pid={rec.get('owner_pid')})."
                )
            else:
                print(f"No stale Juno Game Mode state to recover ({rec.get('reason')}).")
            return 0 if rec.get("ok", True) else 1

        if args.subcommand == "run":
            cmd = list(args.cmd or [])
            if cmd and cmd[0] == "--":
                cmd = cmd[1:]
            if not cmd:
                print(
                    "[juno-game-mode] `run` requires a command (e.g. juno-game-mode run -- ./game)",
                    file=sys.stderr,
                )
                return 2
            rc, info = run_with_game_mode(
                cmd,
                keep_bridge=args.keep_bridge,
                hud=args.hud,
                dry_run=args.dry_run,
            )
            if args.dry_run:
                if args.json:
                    print(json.dumps(info, indent=2))
                else:
                    print(
                        f"[DRY-RUN] Would run: {' '.join(info['argv'])} "
                        f"(profile={info['profile']}, hud={'on' if info['hud'] else 'off'})"
                    )
            return rc
    except RuntimeError as exc:
        print(f"[juno-game-mode] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
