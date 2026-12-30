#!/usr/bin/env python3
"""Juno OS 1.0 — Stage A Juno Game Mode State Machine & CLI (`juno-game-mode`).

Subcommands:
  on       Enter Juno Game Mode (reversible, idempotent)
  off      Exit Juno Game Mode and restore all saved settings (idempotent)
  status   Display current Game Mode status, detected profile, and skipped hooks
  run      Launch `<cmd...>` inside crash-safe Game Mode (SIGINT/SIGTERM/EXIT cleanup)

Flags:
  --keep-bridge   Keep `juno-bridge` daemon untouched (recorded in state)
  --hud           Export `MANGOHUD=1` for launched game processes (`run` / state)
  --dry-run       Report planned actions without modifying state or calling OS hooks
  --json          Emit structured JSON output (for `status` / automation)

Hard guardrails:
  - Reversible state stored strictly at `$XDG_RUNTIME_DIR/juno-game-mode.json` (`0o600`).
  - Zero hardcoded passwords, zero writes to `vendor/juno_v2`, LF line endings only.
"""

from __future__ import annotations

import argparse
import atexit
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import stat
import subprocess
import sys
from typing import Any, Callable
import urllib.request

UI_ROOT = Path(__file__).resolve().parents[1]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import load_hardware_info, sanitize_child_env  # noqa: E402
from host.ipc import send_command  # noqa: E402

VALID_PROFILES = ("virtualbox", "celeron_compact", "full_victus")
OLLAMA_BASE_URL = "http://127.0.0.1:11434"


def _validate_runtime_dir(rt_dir: Path) -> None:
    """Ensure runtime directory exists, is a real directory (not a symlink), and is owned by `os.getuid()`."""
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


def state_file_path(environ: dict[str, str] | None = None) -> Path:
    """Resolve `$XDG_RUNTIME_DIR/juno-game-mode.json`, validating existence and `os.getuid()` ownership."""
    env = os.environ if environ is None else environ
    runtime = env.get("XDG_RUNTIME_DIR", "").strip()
    if not runtime:
        raise RuntimeError(
            "XDG_RUNTIME_DIR is unset; refusing unsafe /tmp fallback for juno-game-mode.json"
        )
    rt_dir = Path(runtime)
    _validate_runtime_dir(rt_dir)
    return rt_dir / "juno-game-mode.json"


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


def read_state_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def is_game_mode_active(path: Path | None = None) -> bool:
    """Fast check used by `juno-monitor` and `juno-shell-ui` to see if Game Mode is active."""
    try:
        target = path or state_file_path()
    except RuntimeError:
        return False
    data = read_state_file(target)
    return bool(data and data.get("active") is True)


def _read_boot_id() -> str:
    boot_id_file = Path("/proc/sys/kernel/random/boot_id")
    if boot_id_file.is_file():
        try:
            return boot_id_file.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            return ""
    return ""


def _default_is_pid_alive(pid: int) -> bool:
    """Return True if `pid` is an active same-UID process."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Owned by a different UID -> cannot be our session's Game Mode owner
        return False
    except OSError:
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
    except Exception:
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
    except Exception:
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


def _default_start_inhibitor() -> int | None:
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
        return int(proc.pid)
    except OSError:
        return None


def _default_stop_inhibitor(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 1 or not sys.platform.startswith("linux"):
        return False
    # Verify PID belongs to our inhibitor before signaling (avoid PID-reuse mishaps)
    cmdline_file = Path(f"/proc/{pid}/cmdline")
    if cmdline_file.is_file():
        try:
            raw = cmdline_file.read_bytes().decode("utf-8", errors="ignore")
            if "systemd-inhibit" not in raw and "sleep" not in raw:
                return False
        except OSError:
            return False
    try:
        if hasattr(os, "killpg"):
            try:
                os.killpg(pid, signal.SIGTERM)
                return True
            except OSError:
                pass
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def _default_unload_ollama(base_url: str = OLLAMA_BASE_URL) -> list[str]:
    """Unload any loaded Ollama models via `keep_alive: 0` on loopback `127.0.0.1:11434`."""
    unloaded: list[str] = []
    try:
        req = urllib.request.Request(f"{base_url.rstrip('/')}/api/ps", method="GET")
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return unloaded

    models = payload.get("models", []) if isinstance(payload, dict) else []
    if not isinstance(models, list):
        return unloaded

    for item in models:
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
            with urllib.request.urlopen(post, timeout=1.2):
                unloaded.append(name)
        except Exception:
            continue
    return unloaded


def _default_signal_monitors(pause: bool) -> int:
    """Signal any running user-owned `juno_monitor.py` instances to pause/resume `/proc` polling."""
    if not sys.platform.startswith("linux") or not hasattr(signal, "SIGUSR1"):
        return 0
    sig = signal.SIGUSR1 if pause else signal.SIGUSR2
    my_uid = os.getuid()
    my_pid = os.getpid()
    signaled = 0
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return 0
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid <= 1 or pid == my_pid:
            continue
        try:
            if entry.stat().st_uid != my_uid:
                continue
            cmdline = (entry / "cmdline").read_bytes().decode("utf-8", errors="ignore")
            if "juno_monitor.py" in cmdline:
                os.kill(pid, sig)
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
    stop_inhibitor: Callable[[int], bool] = _default_stop_inhibitor
    unload_ollama: Callable[[], list[str]] = _default_unload_ollama
    signal_monitors: Callable[[bool], int] = _default_signal_monitors
    which: Callable[[str], str | None] = _default_which
    now_iso: Callable[[], str] = _default_now_iso
    detect_profile: Callable[[], str] = field(default=detect_hardware_profile)


def enter_game_mode(
    *,
    keep_bridge: bool = False,
    hud: bool = False,
    dry_run: bool = False,
    command: list[str] | None = None,
    owner_pid: int | None = None,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
) -> dict[str, Any]:
    """Enter Juno Game Mode cleanly and reversibly (idempotent if already active)."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    profile = op.detect_profile()
    caps = profile_capabilities(profile)
    skipped = list(caps["skipped"])

    existing = read_state_file(target)
    if existing and existing.get("active") is True:
        return {
            "ok": True,
            "active": True,
            "already_active": True,
            "dry_run": dry_run,
            "profile": existing.get("profile", profile),
            "state_path": str(target),
            "state": existing,
            "skipped": existing.get("skipped", skipped),
        }

    planned_actions = ["shell:game-mode-enter", "monitor:pause"]
    if caps["sleep_inhibit"]:
        planned_actions.append("systemd-inhibit:start")
    if caps["power_profile"]:
        planned_actions.append("powerprofilesctl:performance")
    if caps["ollama_unload"]:
        planned_actions.append("ollama:unload-idle")

    if dry_run:
        return {
            "ok": True,
            "active": False,
            "already_active": False,
            "dry_run": True,
            "profile": profile,
            "keep_bridge": keep_bridge,
            "hud": hud,
            "state_path": str(target),
            "planned_actions": planned_actions,
            "skipped": skipped,
        }

    prev_power: str | None = op.get_power_profile() if caps["power_profile"] else None
    if caps["power_profile"] and prev_power is None and "powerprofilesctl" not in skipped:
        skipped.append("powerprofilesctl (unavailable)")

    effective_owner_pid = int(owner_pid) if owner_pid is not None else os.getpid()
    boot_id = _read_boot_id()

    state: dict[str, Any] = {
        "active": True,
        "started_at": op.now_iso(),
        "owner_pid": effective_owner_pid,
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
        "monitor_paused": True,
        "ollama_unloaded": [],
        "skipped": list(skipped),
        "command": list(command or []),
    }

    # 1. Persist initial state BEFORE mutating power profile or spawning sleep inhibitor
    write_state_file(target, state)

    power_changed = False
    inhibitor_pid: int | None = None
    unloaded_models: list[str] = []
    try:
        if caps["power_profile"] and prev_power is not None:
            power_changed = bool(op.set_power_profile("performance"))
            if not power_changed:
                state["previous"]["power_profile"] = None

        if caps["sleep_inhibit"]:
            inhibitor_pid = op.start_inhibitor()
            if inhibitor_pid is None and "systemd-inhibit" not in skipped:
                skipped.append("systemd-inhibit (unavailable)")
            state["inhibitor_pid"] = inhibitor_pid

        if caps["ollama_unload"]:
            unloaded_models = op.unload_ollama()
            state["ollama_unloaded"] = unloaded_models

        state["skipped"] = skipped
        write_state_file(target, state)
    except Exception:
        if inhibitor_pid is not None and inhibitor_pid > 1:
            try:
                op.stop_inhibitor(inhibitor_pid)
            except Exception:
                pass
        if power_changed and prev_power is not None:
            try:
                op.set_power_profile(prev_power)
            except Exception:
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
    """Exit Juno Game Mode and restore all saved settings (idempotent if already inactive)."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    existing = read_state_file(target)

    if not existing or existing.get("active") is not True:
        unlink_ok, unlink_err = (True, "") if dry_run else remove_state_file(target)
        return {
            "ok": unlink_ok,
            "active": False,
            "already_inactive": True,
            "dry_run": dry_run,
            "state_path": str(target),
            "unlink_error": unlink_err,
        }

    prev = existing.get("previous") if isinstance(existing.get("previous"), dict) else {}
    prev_power = prev.get("power_profile")
    inhibitor_pid = existing.get("inhibitor_pid")

    planned_actions = ["shell:game-mode-exit", "monitor:resume", "state:remove"]
    if isinstance(inhibitor_pid, int) and inhibitor_pid > 1:
        planned_actions.append(f"systemd-inhibit:stop({inhibitor_pid})")
    if isinstance(prev_power, str) and prev_power:
        planned_actions.append(f"powerprofilesctl:restore({prev_power})")

    if dry_run:
        return {
            "ok": True,
            "active": True,
            "already_inactive": False,
            "dry_run": True,
            "state_path": str(target),
            "planned_actions": planned_actions,
        }

    power_restored = False
    if isinstance(prev_power, str) and prev_power:
        power_restored = bool(op.set_power_profile(prev_power))

    inhibitor_stopped = False
    if isinstance(inhibitor_pid, int) and inhibitor_pid > 1:
        inhibitor_stopped = bool(op.stop_inhibitor(inhibitor_pid))

    unlink_ok, unlink_err = remove_state_file(target)
    ipc_ok, ipc_err = op.send_ipc("game-mode-exit")
    monitors_signaled = op.signal_monitors(False)

    return {
        "ok": unlink_ok,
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
    }


def recover_stale_game_mode(
    *,
    dry_run: bool = False,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
    pid_alive_fn: Callable[[int], bool] = _default_is_pid_alive,
) -> dict[str, Any]:
    """Recover leftover `juno-game-mode.json` if `owner_pid` is dead or from a previous boot."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    existing = read_state_file(target)
    if not existing or existing.get("active") is not True:
        return {
            "ok": True,
            "recovered": False,
            "reason": "inactive",
            "state_path": str(target),
        }

    owner_pid = existing.get("owner_pid")
    saved_boot = str(existing.get("boot_id") or "").strip()
    cur_boot = _read_boot_id()
    boot_mismatch = bool(saved_boot and cur_boot and saved_boot != cur_boot)

    owner_alive = (
        not boot_mismatch
        and isinstance(owner_pid, int)
        and not isinstance(owner_pid, bool)
        and owner_pid > 1
        and owner_pid != os.getpid()
        and bool(pid_alive_fn(owner_pid))
    )
    if owner_alive:
        return {
            "ok": True,
            "recovered": False,
            "reason": "owner_alive",
            "owner_pid": owner_pid,
            "state_path": str(target),
        }

    exit_res = exit_game_mode(dry_run=dry_run, state_path=target, ops=op)
    return {
        "ok": bool(exit_res.get("ok", True)),
        "recovered": not dry_run,
        "dry_run": dry_run,
        "reason": "boot_mismatch" if boot_mismatch else "dead_owner_pid",
        "owner_pid": owner_pid,
        "state_path": str(target),
        "exit_result": exit_res,
    }


def get_game_mode_status(
    *,
    state_path: Path | None = None,
    ops: SystemOps | None = None,
) -> dict[str, Any]:
    """Return structured status of Game Mode, hardware profile, and skipped hooks."""
    op = ops or SystemOps()
    target = state_path or state_file_path()
    profile = op.detect_profile()
    caps = profile_capabilities(profile)
    existing = read_state_file(target)
    active = bool(existing and existing.get("active") is True)
    return {
        "active": active,
        "profile": existing.get("profile", profile) if active and existing else profile,
        "state_path": str(target),
        "started_at": existing.get("started_at") if active and existing else None,
        "keep_bridge": bool(existing.get("keep_bridge", False)) if active and existing else False,
        "hud": bool(existing.get("hud", False)) if active and existing else False,
        "inhibitor_pid": existing.get("inhibitor_pid") if active and existing else None,
        "previous_power_profile": (
            (existing.get("previous") or {}).get("power_profile") if active and existing else None
        ),
        "ollama_unloaded": existing.get("ollama_unloaded", []) if active and existing else [],
        "skipped": existing.get("skipped", caps["skipped"]) if active and existing else caps["skipped"],
        "command": existing.get("command", []) if active and existing else [],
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
    """Run `<cmd...>` inside crash-safe Game Mode with SIGINT/SIGTERM/EXIT restoration."""
    op = ops or SystemOps()
    profile = op.detect_profile()
    argv, child_env, run_skipped = build_run_invocation(
        cmd, profile=profile, hud=hud, which_fn=op.which
    )

    if dry_run:
        enter_res = enter_game_mode(
            keep_bridge=keep_bridge,
            hud=hud,
            dry_run=True,
            command=cmd,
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
        keep_bridge=keep_bridge,
        hud=hud,
        dry_run=False,
        command=cmd,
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

    for sig_name in ("SIGINT", "SIGTERM"):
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
            exit_code = int(runner(argv, child_env))
        else:
            proc = subprocess.Popen(argv, env=child_env, start_new_session=True)
            child_proc["proc"] = proc
            exit_code = int(proc.wait())
    except KeyboardInterrupt:
        proc = child_proc["proc"]
        if proc is not None and proc.poll() is None:
            _terminate_child_process_group(proc)
        sig_num = caught_sig["num"]
        exit_code = (128 + sig_num) if sig_num else 130
    except FileNotFoundError:
        print(f"[juno-game-mode] Command not found: {argv[0]}", file=sys.stderr)
        exit_code = 127
    finally:
        for sig, old_handler in prev_handlers.items():
            try:
                signal.signal(sig, old_handler)
            except (ValueError, OSError):
                pass
        cleanup()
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
    state_lbl = "ACTIVE" if st["active"] else "INACTIVE"
    lines = [
        f"Juno Game Mode: {state_lbl}",
        f"  Profile:      {st['profile']}",
        f"  State file:   {st['state_path']}",
    ]
    if st["active"]:
        lines.append(f"  Started:      {st['started_at']}")
        lines.append(f"  HUD:          {'MANGOHUD=1' if st['hud'] else 'off'}")
        lines.append(f"  Keep bridge:  {'yes' if st['keep_bridge'] else 'no'}")
        if st.get("inhibitor_pid"):
            lines.append(f"  Inhibitor:    PID {st['inhibitor_pid']}")
        if st.get("previous_power_profile"):
            lines.append(f"  Power saved:  {st['previous_power_profile']} -> performance")
        if st.get("ollama_unloaded"):
            lines.append(f"  Ollama freed: {', '.join(st['ollama_unloaded'])}")
        if st.get("command"):
            lines.append(f"  Command:      {' '.join(st['command'])}")
    skipped = st.get("skipped") or []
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

    p_st = sub.add_parser("status", help="Show Juno Game Mode status")
    p_st.add_argument("--json", action="store_true", help="Output JSON")

    p_rec = sub.add_parser("recover", help="Recover stale Game Mode state if owner_pid is dead")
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
                keep_bridge=args.keep_bridge,
                hud=args.hud,
                dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps(res, indent=2))
            elif args.dry_run:
                print(
                    f"[DRY-RUN] Would enter Juno Game Mode (profile={res['profile']}, "
                    f"actions={', '.join(res['planned_actions'])}, "
                    f"skipped={', '.join(res['skipped']) or 'none'})"
                )
            elif res.get("already_active"):
                print(f"Juno Game Mode is already active (profile={res['profile']}).")
            else:
                print(f"Juno Game Mode enabled (profile={res['profile']}).")
            return 0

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
                        f"(actions={', '.join(res['planned_actions'])})"
                    )
            elif res.get("already_inactive"):
                print("Juno Game Mode is already inactive.")
            else:
                print("Juno Game Mode disabled; desktop and settings restored.")
            return 0

        if args.subcommand == "status":
            st = get_game_mode_status()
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
                print(f"Recovered stale Juno Game Mode state (owner_pid={rec.get('owner_pid')}).")
            else:
                print(f"No stale Juno Game Mode state to recover ({rec.get('reason')}).")
            return 0 if rec.get("ok", True) else 1

        if args.subcommand == "run":
            cmd = list(args.cmd or [])
            if cmd and cmd[0] == "--":
                cmd = cmd[1:]
            if not cmd:
                print("[juno-game-mode] `run` requires a command (e.g. juno-game-mode run -- ./game)", file=sys.stderr)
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
