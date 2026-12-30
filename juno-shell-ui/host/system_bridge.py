"""Juno OS 1.0 Phase 4 — Safe Real OS Command & Hardware Telemetry Dispatcher."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading
import time
from typing import Any
import wave


from host.config import sanitize_child_env, sync_foot_theme_now, sync_zen_theme_now

ALLOWED_UPDATE_CHANNELS: frozenset[str] = frozenset({"stable", "dev"})
DEFAULT_JUNO_UPDATE_BIN = "/usr/local/bin/juno-update"

_SPAWN_LOCK = threading.Lock()
_SPAWNED_PROCS: list[subprocess.Popen[Any]] = []


def _reap_spawned_children() -> int:
    """Reap any exited detached child processes to prevent zombie (`<defunct>`) accumulation."""
    reaped = 0
    with _SPAWN_LOCK:
        alive: list[subprocess.Popen[Any]] = []
        for proc in _SPAWNED_PROCS:
            if proc.poll() is None:
                alive.append(proc)
            else:
                reaped += 1
        _SPAWNED_PROCS[:] = alive
    return reaped


def _load_runtime_hardware_env(environ: Mapping[str, str]) -> dict[str, str]:
    """Read `/run/user/$UID/juno/hardware-profile.env` (or `/etc/juno/hardware-profile.env`)."""
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    rt = environ.get("XDG_RUNTIME_DIR", "").strip() or f"/run/user/{uid}"
    for cand in (Path(rt) / "juno" / "hardware-profile.env", Path("/etc/juno/hardware-profile.env")):
        if cand.is_file():
            out: dict[str, str] = {}
            try:
                for line in cand.read_text(encoding="utf-8", errors="ignore").splitlines():
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k:
                        out[k] = v
            except OSError:
                pass
            if out:
                return out
    return {}


def _spawn_detached(
    argv: list[str],
    *,
    base_env: Mapping[str, str] | None = None,
) -> bool:
    """Spawn a detached OS process with sanitized env (`LD_PRELOAD`/VM flags stripped) and reap on exit."""
    if not argv:
        return False
    _reap_spawned_children()
    exe = shutil.which(argv[0])
    if exe is None and not Path(argv[0]).is_file():
        return False
    clean_env = sanitize_child_env(base_env)
    for hw_k, hw_v in _load_runtime_hardware_env(clean_env).items():
        clean_env.setdefault(hw_k, hw_v)
    clean_env.setdefault("GTK_A11Y", "none")
    try:
        proc = subprocess.Popen(
            [exe or argv[0], *argv[1:]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=clean_env,
        )
    except OSError:
        return False

    with _SPAWN_LOCK:
        _SPAWNED_PROCS.append(proc)

    def _wait_and_reap(p: subprocess.Popen[Any]) -> None:
        try:
            p.wait()
        except Exception:
            pass
        with _SPAWN_LOCK:
            if p in _SPAWNED_PROCS:
                _SPAWNED_PROCS.remove(p)

    threading.Thread(target=_wait_and_reap, args=(proc,), daemon=True).start()
    return True


def _run_quick(argv: list[str], timeout: float = 1.5) -> tuple[bool, str]:
    if not argv or shutil.which(argv[0]) is None:
        return False, ""
    try:
        res = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
            check=False,
            env=sanitize_child_env(),
        )
        return res.returncode == 0, (res.stdout or "").strip()
    except Exception:
        return False, ""


def launch_app(target: str, arg: str = "") -> tuple[bool, str]:
    """Launch a real Juno OS application from an explicit allowlist."""
    key = (target or "").strip().lower()

    if key in ("browser", "zen", "zen-browser"):
        # Ensure Zen Browser opens with the latest active Juno theme from shell.toml
        sync_zen_theme_now()
        if _spawn_detached(["juno-browser"]):
            return True, "Launched Zen Browser"
        if _spawn_detached(["flatpak", "run", "app.zen_browser.zen"]):
            return True, "Launched Zen Browser (Flatpak)"
        return False, "Zen Browser not found"

    if key in ("terminal", "foot"):
        if key == "terminal" and _spawn_detached(["juno-terminal"]):
            return True, "Launched Juno Terminal"
        sync_foot_theme_now()
        for cmd in (["foot"], ["alacritty"], ["xterm"]):
            if _spawn_detached(cmd):
                return True, "Launched Terminal"
        return False, "Terminal not found"

    if key in ("devifer",):
        for cmd in (
            (["juno-devifer", "--project", arg] if arg else ["juno-devifer"]),
            (["devifer", "--project", arg] if arg else ["devifer"]),
        ):
            if _spawn_detached(cmd):
                return True, "Launched Devifer"
        return False, "Devifer not found"

    if key in ("files", "explorer"):
        home = str(Path.home())
        for cmd in (
            ["thunar", home],
            ["nautilus", home],
            ["pcmanfm", home],
            ["devifer"],
        ):
            if _spawn_detached(cmd):
                return True, f"Launched {cmd[0]}"
        return False, "File manager not found"

    if key in ("monitor", "taskmgr"):
        if _spawn_detached(["juno-monitor"]):
            return True, "Launched Juno Task Manager"
        for cmd in (
            ["juno-terminal", "-e", "htop"],
            ["foot", "-e", "htop"],
            ["juno-terminal", "-e", "top"],
            ["foot", "-e", "top"],
        ):
            if shutil.which(cmd[0]) and shutil.which(cmd[-1]):
                if _spawn_detached(cmd):
                    return True, "Launched System Monitor"
        if _spawn_detached(["juno-terminal"]):
            return True, "Launched Terminal"
        return False, "Monitor not found"

    if key in (
        "chat",
        "word",
        "slides",
        "gallery",
        "piano",
        "settings",
        "workspace",
        "ledger",
        "storyboard",
        "study",
        "translator",
    ):
        if _spawn_detached(["juno-app", key]):
            return True, f"Launched Juno {key.title()}"
        return False, f"juno-app {key} not found"

    if key == "lock":
        for cmd in (["juno-lock-ui", "--lock"], ["juno-lock", "--lock"]):
            if _spawn_detached(cmd):
                return True, "Locking session"
        return False, "juno-lock not found"

    if key == "boot_preview":
        for cmd in (["juno-lock-ui", "--preview-boot"], ["juno-lock", "--preview-boot"]):
            if _spawn_detached(cmd):
                return True, "Previewing 6.90s boot sequence"
        return False, "juno-lock not found"

    if key == "boot_full":
        for cmd in (["juno-lock-ui", "--boot"], ["juno-lock", "--boot"]):
            if _spawn_detached(cmd):
                return True, "Replaying boot & lockscreen"
        return False, "juno-lock not found"

    return False, f"Unknown app target: {key}"


def trigger_screenshot() -> tuple[bool, str]:
    """Capture a Wayland screenshot via `grim` into `~/Pictures/Screenshots/`."""
    out_dir = Path.home() / "Pictures" / "Screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    dest = out_dir / f"Juno_{stamp}.png"
    ok, _ = _run_quick(["grim", str(dest)], timeout=4.0)
    if ok:
        return True, f"Saved {dest.name}"
    return False, "grim not available in this session"


def set_volume(pct: int) -> bool:
    clamped = max(0, min(100, int(pct)))
    ok, _ = _run_quick(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{clamped}%"])
    return ok


def toggle_mute(muted: bool | None = None) -> bool:
    arg = "toggle" if muted is None else ("1" if muted else "0")
    ok, _ = _run_quick(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", arg])
    return ok


def set_brightness(pct: int) -> bool:
    clamped = max(15, min(100, int(pct)))
    ok, _ = _run_quick(["brightnessctl", "set", f"{clamped}%"])
    return ok


def set_wifi(enabled: bool) -> bool:
    ok, _ = _run_quick(["nmcli", "radio", "wifi", "on" if enabled else "off"])
    return ok


def set_bluetooth(enabled: bool) -> bool:
    ok, _ = _run_quick(["bluetoothctl", "power", "on" if enabled else "off"])
    return ok


def set_night_light(enabled: bool) -> bool:
    if enabled:
        # Start gentle 4500K evening warmth via wlsunset if installed
        if shutil.which("wlsunset"):
            _run_quick(["pkill", "-x", "wlsunset"])
            return _spawn_detached(["wlsunset", "-T", "6500", "-t", "4500"])
        return False
    ok, _ = _run_quick(["pkill", "-x", "wlsunset"])
    return ok


def set_power_profile(mode: str) -> bool:
    mapping = {
        "power saver": "power-saver",
        "power_saver": "power-saver",
        "balanced": "balanced",
        "performance": "performance",
    }
    target = mapping.get(mode.strip().lower(), "balanced")
    ok, _ = _run_quick(["powerprofilesctl", "set", target])
    return ok


def suspend_system() -> bool:
    """Lock the Wayland session first, then invoke `systemctl suspend`."""
    locked, _ = launch_app("lock")
    if locked:
        time.sleep(0.25)
    ok, _ = _run_quick(["systemctl", "suspend"], timeout=3.0)
    return ok


def reboot_system() -> bool:
    """Invoke `systemctl reboot` cleanly."""
    ok, _ = _run_quick(["systemctl", "reboot"], timeout=3.0)
    return ok


def shutdown_system() -> bool:
    """Invoke `systemctl poweroff` cleanly."""
    ok, _ = _run_quick(["systemctl", "poweroff"], timeout=3.0)
    return ok


def _ensure_chime_wav() -> Path | None:
    """Generate a subtle, warm two-tone sine chime WAV once in /tmp for PipeWire playback."""
    dest = Path("/tmp/juno-alert-chime.wav")
    if dest.is_file() and dest.stat().st_size > 1000:
        return dest
    try:
        rate = 22050
        dur = 0.42
        frames = int(rate * dur)
        samples = bytearray()
        for i in range(frames):
            t = i / rate
            freq = 528.0 if t < 0.18 else 660.0
            env = math.sin(min(1.0, t / 0.02) * math.pi * 0.5) * math.exp(-t * 5.2)
            val = int(max(-32767, min(32767, math.sin(2.0 * math.pi * freq * t) * 14000 * env)))
            samples.extend(struct.pack("<h", val))
        with wave.open(str(dest), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(bytes(samples))
        return dest
    except Exception:
        return None


def play_alert_chime() -> bool:
    """Play a subtle non-blocking PipeWire chime if audio tools are available."""
    sys_sounds = (
        Path("/usr/share/sounds/freedesktop/stereo/complete.oga"),
        Path("/usr/share/sounds/freedesktop/stereo/bell.oga"),
    )
    sound_file: Path | None = next((p for p in sys_sounds if p.is_file()), None)
    if sound_file is None:
        sound_file = _ensure_chime_wav()
    if sound_file is None:
        return False
    for player in ("pw-play", "paplay", "aplay"):
        if shutil.which(player):
            if player == "aplay" and sound_file.suffix != ".wav":
                wav = _ensure_chime_wav()
                if wav is None:
                    continue
                return _spawn_detached([player, "-q", str(wav)])
            return _spawn_detached([player, str(sound_file)])
    return False


def open_user_path(raw_path: str) -> tuple[bool, str]:
    target = Path(os.path.expanduser(raw_path or ""))
    if not target.exists():
        return False, f"Path not found: {raw_path}"
    if target.is_dir():
        for fm in ("thunar", "nautilus", "pcmanfm", "xdg-open"):
            if _spawn_detached([fm, str(target)]):
                return True, f"Opened {target.name}"
    if _spawn_detached(["xdg-open", str(target)]):
        return True, f"Opened {target.name}"
    return False, f"No handler for {target.name}"


def validate_update_channel(raw_channel: Any) -> str:
    """Strictly allowlist update channel to `{'stable', 'dev'}` (rejects shell metacharacters / unknown values)."""
    if not isinstance(raw_channel, str):
        raise ValueError(f"Invalid update channel: {raw_channel!r}")
    ch = raw_channel.strip()
    if ch not in ALLOWED_UPDATE_CHANNELS:
        raise ValueError(f"Invalid update channel {raw_channel!r}; expected 'stable' or 'dev'")
    return ch


def run_juno_update_apply(
    channel: str,
    *,
    juno_update_bin: str = DEFAULT_JUNO_UPDATE_BIN,
    timeout: float = 600.0,
) -> tuple[bool, str]:
    """Invoke `/usr/local/bin/juno-update apply --channel <stable|dev>` directly via `shell=False` argv."""
    try:
        ch = validate_update_channel(channel)
    except ValueError as exc:
        return False, str(exc)

    bin_path = Path(juno_update_bin)
    if bin_path.is_file():
        argv = [str(bin_path), "apply", "--channel", ch]
    else:
        found = shutil.which("juno-update")
        if found:
            argv = [found, "apply", "--channel", ch]
        else:
            local_script = Path(__file__).resolve().parent / "juno_update.py"
            if not local_script.is_file():
                return False, "juno-update binary not found"
            argv = [sys.executable, "-B", str(local_script), "apply", "--channel", ch]

    try:
        res = subprocess.run(
            argv,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
            env=sanitize_child_env(),
        )
    except OSError as exc:
        return False, f"Failed to execute juno-update: {exc}"
    except subprocess.TimeoutExpired:
        return False, "juno-update apply timed out"

    out_msg = (res.stdout or "").strip()
    err_msg = (res.stderr or "").strip()
    if res.returncode == 0:
        first_line = out_msg.splitlines()[0] if out_msg else f"Updated ({ch} channel)"
        return True, first_line
    return False, (err_msg or out_msg or f"juno-update exited with status {res.returncode}")


def run_terminal_command(cmd: str) -> tuple[bool, str]:
    clean = (cmd or "").strip()
    if not clean:
        return launch_app("terminal")
    if _spawn_detached(["juno-terminal", "-e", "bash", "-lc", f"{clean}; exec bash"]):
        return True, f"Running {clean}"
    if _spawn_detached(["foot", "-e", "bash", "-lc", f"{clean}; exec bash"]):
        return True, f"Running {clean}"
    return False, "Terminal not found"


def scan_quick_files(home_dir: Path | None = None, limit: int = 24) -> list[dict[str, Any]]:
    """List top-level non-hidden user directories and Juno folders for Spotlight."""
    home = home_dir or Path.home()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    roots = [home / "Juno", home]
    for root in roots:
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            continue
        for p in entries:
            if p.name.startswith("."):
                continue
            sp = str(p)
            if sp in seen:
                continue
            seen.add(sp)
            rel = "~/" + str(p.relative_to(home)).replace("\\", "/")
            out.append({"name": p.name, "path": sp, "displayPath": rel, "isDir": p.is_dir()})
            if len(out) >= limit:
                return out
    return out


def read_system_telemetry() -> dict[str, Any]:
    """Read real Linux battery, volume, Wi-Fi, and memory stats with safe desktop/VM fallbacks."""
    # 1. Battery from /sys/class/power_supply/BAT*
    bat_pct = 85
    charging = False
    has_battery = False
    ps_dir = Path("/sys/class/power_supply")
    if ps_dir.is_dir():
        for entry in sorted(ps_dir.iterdir()):
            if entry.name.startswith("BAT"):
                cap_file = entry / "capacity"
                st_file = entry / "status"
                if cap_file.is_file():
                    try:
                        bat_pct = max(0, min(100, int(cap_file.read_text().strip())))
                        has_battery = True
                    except Exception:
                        pass
                if st_file.is_file():
                    try:
                        charging = st_file.read_text().strip() in ("Charging", "Full")
                    except Exception:
                        pass
                break

    # 2. Volume via wpctl
    vol_pct = 72
    muted = False
    ok_v, out_v = _run_quick(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if ok_v and "Volume:" in out_v:
        muted = "MUTED" in out_v.upper()
        try:
            num = float(out_v.split("Volume:", 1)[1].strip().split()[0])
            vol_pct = max(0, min(100, int(round(num * 100.0))))
        except Exception:
            pass

    # 3. Wi-Fi radio state via nmcli
    wifi_on = True
    ok_w, out_w = _run_quick(["nmcli", "radio", "wifi"])
    if ok_w and out_w:
        wifi_on = out_w.strip().lower() == "enabled"

    # 4. Memory via /proc/meminfo
    ram_used_mb = 436
    ram_total_mb = 16384
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            vals: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    parts = v.strip().split()
                    if parts and parts[0].isdigit():
                        vals[k.strip()] = int(parts[0])
            total_kb = vals.get("MemTotal", 0)
            avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
            if total_kb > 0:
                ram_total_mb = total_kb // 1024
                ram_used_mb = max(0, (total_kb - avail_kb) // 1024)
        except Exception:
            pass

    return {
        "batteryPct": bat_pct,
        "charging": charging,
        "hasBattery": has_battery,
        "volume": vol_pct,
        "muted": muted,
        "wifi": wifi_on,
        "ramUsedMb": ram_used_mb,
        "ramTotalMb": ram_total_mb,
        "user": os.environ.get("USER", "owner"),
    }
