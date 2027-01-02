"""Juno OS 1.0 Phase 4 — Real Linux `/proc` Telemetry & Safe Process Control Engine.

Zero external Python dependencies (uses Python stdlib `/proc`, `/sys`, `os.statvfs`,
and fast non-blocking `systemctl` queries). Designed to poll every 1.5s only while
the Juno Task Manager window is open (zero idle CPU when closed).
"""

from __future__ import annotations

from collections.abc import Sequence
import configparser
import fnmatch
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from typing import Any

# Critical system/session processes that End Task must never terminate
PROTECTED_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "systemd",
        "init",
        "kthreadd",
        "niri",
        "niri-session",
        "seatd",
        "dbus-daemon",
        "dbus-broker",
        "pipewire",
        "pipewire-pulse",
        "wireplumber",
        "Xwayland",
        "xdg-desktop-portal",
        "xdg-desktop-portal*",
        "swayidle",
        "wl-paste",
        "polkit-*",
        "lxpolkit",
        "juno-session-autostart",
        "juno-shell",
        "juno-shell-ui",
        "juno_shell_ui.py",
        "juno-lock",
        "juno-lock-ui",
        "juno_lock_ui.py",
        "greetd",
        "sshd",
        "login",
        "agetty",
        "NetworkManager",
        "polkitd",
        "udevd",
        "systemd-udevd",
        "systemd-journald",
        "systemd-logind",
    }
)

_PROTECTED_WILDCARD_PATTERNS: tuple[str, ...] = tuple(
    p for p in PROTECTED_PROCESS_NAMES if "*" in p or "?" in p
)

PROC_STATE_LABELS: dict[str, str] = {
    "R": "Running",
    "S": "Sleeping",
    "D": "Disk Sleep",
    "I": "Idle",
    "T": "Stopped",
    "t": "Tracing",
    "Z": "Zombie",
    "X": "Dead",
}

KEY_JUNO_SERVICES: tuple[tuple[str, str, str], ...] = (
    ("juno-bridge.service", "user", "Shared local FastAPI backend for Juno v2 apps"),
    ("niri", "process", "Wayland scrollable-tiling & floating desktop compositor"),
    ("pipewire.service", "user", "PipeWire low-latency audio & media server"),
    ("wireplumber.service", "user", "PipeWire session & policy manager"),
    ("NetworkManager.service", "system", "Network & Wi-Fi connection manager"),
    ("seatd.service", "system", "Wayland seat & input device broker"),
    ("ufw.service", "system", "Uncomplicated Firewall (default deny incoming)"),
    ("systemd-zram-setup@zram0.service", "system", "Compressed zstd in-RAM swap device"),
)


def _load_uid_map() -> dict[int, str]:
    mapping: dict[int, str] = {}
    passwd = Path("/etc/passwd")
    if passwd.is_file():
        try:
            for line in passwd.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split(":")
                if len(parts) >= 3 and parts[2].isdigit():
                    mapping[int(parts[2])] = parts[0]
        except OSError:
            pass
    return mapping


def _format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours:02d}:{mins:02d}:{secs:02d}"
    return f"{hours:02d}:{mins:02d}:{secs:02d}"


def _read_cpu_model_and_cores() -> tuple[str, int]:
    model = "Linux x86_64 Processor"
    cores = os.cpu_count() or 1
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("model name") and ":" in line:
                    model = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
    return model, cores


def _read_proc_stat_jiffies() -> tuple[tuple[int, int], list[tuple[int, int]]]:
    """Return (overall (total, idle), per_core [(total, idle), ...])."""
    overall = (0, 0)
    per_core: list[tuple[int, int]] = []
    p = Path("/proc/stat")
    if not p.is_file():
        return overall, per_core
    try:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.startswith("cpu"):
                continue
            parts = line.split()
            nums = [int(x) for x in parts[1:] if x.isdigit()]
            if len(nums) < 4:
                continue
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
            total = sum(nums)
            if parts[0] == "cpu":
                overall = (total, idle)
            elif parts[0][3:].isdigit():
                per_core.append((total, idle))
    except OSError:
        pass
    return overall, per_core


def _read_mem_and_zram() -> dict[str, Any]:
    vals: dict[str, int] = {}
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                parts = v.strip().split()
                if parts and parts[0].isdigit():
                    vals[k.strip()] = int(parts[0])
        except OSError:
            pass

    total_kb = vals.get("MemTotal", 0)
    avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
    cached_kb = vals.get("Cached", 0) + vals.get("SReclaimable", 0)
    buffers_kb = vals.get("Buffers", 0)
    used_kb = max(0, total_kb - avail_kb)
    swap_total_kb = vals.get("SwapTotal", 0)
    swap_free_kb = vals.get("SwapFree", 0)
    swap_used_kb = max(0, swap_total_kb - swap_free_kb)

    zram_orig_mb = 0.0
    zram_compr_mb = 0.0
    zram_active = False
    mm_stat = Path("/sys/block/zram0/mm_stat")
    if mm_stat.is_file():
        try:
            parts = mm_stat.read_text(encoding="utf-8").split()
            if len(parts) >= 2:
                zram_orig_mb = round(int(parts[0]) / (1024 * 1024), 1)
                zram_compr_mb = round(int(parts[1]) / (1024 * 1024), 1)
                zram_active = True
        except Exception:
            pass
    elif Path("/proc/swaps").is_file():
        try:
            swaps = Path("/proc/swaps").read_text(encoding="utf-8", errors="replace")
            if "zram" in swaps:
                zram_active = True
        except OSError:
            pass

    pct = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0
    return {
        "usedMb": round(used_kb / 1024.0, 1),
        "availableMb": round(avail_kb / 1024.0, 1),
        "totalMb": round(total_kb / 1024.0, 1),
        "cachedMb": round((cached_kb + buffers_kb) / 1024.0, 1),
        "pct": pct,
        "swapUsedMb": round(swap_used_kb / 1024.0, 1),
        "swapTotalMb": round(swap_total_kb / 1024.0, 1),
        "zramActive": zram_active,
        "zramOrigMb": zram_orig_mb,
        "zramComprMb": zram_compr_mb,
    }


def _read_disk_counters() -> tuple[int, int]:
    """Return cumulative (sectors_read, sectors_written) across physical block devices."""
    r_sec = 0
    w_sec = 0
    ds = Path("/proc/diskstats")
    if not ds.is_file():
        return 0, 0
    dev_re = re.compile(r"^(sd[a-z]+|nvme\d+n\d+|vd[a-z]+|mmcblk\d+)$")
    try:
        for line in ds.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) < 10:
                continue
            if dev_re.match(parts[2]):
                r_sec += int(parts[5])
                w_sec += int(parts[9])
    except Exception:
        pass
    return r_sec, w_sec


def _read_gpu_list() -> list[dict[str, Any]]:
    """Read GPU 0 (Intel UHD) + GPU 1 (NVIDIA RTX 4050) using juno-bridge hardware_api."""
    bridge_root = Path(__file__).resolve().parents[2] / "juno-bridge"
    if bridge_root.is_dir() and str(bridge_root) not in sys.path:
        sys.path.insert(0, str(bridge_root))
    try:
        from daemon.hardware_api import read_gpu_telemetry  # type: ignore[import-not-found]

        data = read_gpu_telemetry()
        gpus = data.get("gpus") if isinstance(data, dict) else []
        return gpus if isinstance(gpus, list) else []
    except Exception:
        return []


def _read_net_counters() -> tuple[str, int, int]:
    """Return (primary_iface, rx_bytes, tx_bytes) summing non-loopback interfaces."""
    p = Path("/proc/net/dev")
    if not p.is_file():
        return "eth0", 0, 0
    primary = ""
    rx_total = 0
    tx_total = 0
    best_bytes = -1
    try:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines()[2:]:
            if ":" not in line:
                continue
            iface, rest = line.split(":", 1)
            iface = iface.strip()
            if not iface or iface == "lo":
                continue
            cols = rest.split()
            if len(cols) < 10:
                continue
            rx = int(cols[0])
            tx = int(cols[8])
            rx_total += rx
            tx_total += tx
            if (rx + tx) > best_bytes:
                best_bytes = rx + tx
                primary = iface
    except Exception:
        pass
    return primary or "eth0", rx_total, tx_total


def parse_niri_startup_entries(config_path: Path) -> list[dict[str, str]]:
    """Parse `spawn-at-startup` entries from `~/.config/niri/config.kdl`."""
    entries: list[dict[str, str]] = []
    if not config_path.is_file():
        return entries
    pat = re.compile(r'^\s*spawn-at-startup\s+(.+)$')
    try:
        for raw_line in config_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("//") or line.startswith("#"):
                continue
            m = pat.match(line)
            if not m:
                continue
            tokens = re.findall(r'"([^"]+)"', m.group(1))
            if not tokens:
                continue
            cmd_str = " ".join(tokens)
            name = Path(tokens[0]).name
            entries.append(
                {
                    "name": name,
                    "source": "niri",
                    "command": cmd_str,
                    "status": "Enabled",
                }
            )
    except OSError:
        pass
    return entries


def read_startup_apps(home_dir: Path | None = None) -> list[dict[str, str]]:
    """Collect real startup apps from niri config.kdl, ~/.config/autostart/, and user systemd."""
    home = home_dir or Path.home()
    items: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add(entry: dict[str, str]) -> None:
        key = (entry["source"], entry["name"].lower())
        if key not in seen:
            seen.add(key)
            items.append(entry)

    # 1. niri spawn-at-startup
    for e in parse_niri_startup_entries(home / ".config" / "niri" / "config.kdl"):
        _add(e)

    # 2. XDG ~/.config/autostart/*.desktop
    autostart_dir = home / ".config" / "autostart"
    if autostart_dir.is_dir():
        for desktop in sorted(autostart_dir.glob("*.desktop")):
            cp = configparser.ConfigParser(interpolation=None)
            try:
                cp.read(desktop, encoding="utf-8")
                if not cp.has_section("Desktop Entry"):
                    continue
                sec = cp["Desktop Entry"]
                name = sec.get("Name", desktop.stem).strip()
                cmd = sec.get("Exec", "").strip()
                hidden = sec.get("Hidden", "false").strip().lower() == "true"
                enabled = sec.get("X-GNOME-Autostart-enabled", "true").strip().lower() != "false"
                _add(
                    {
                        "name": name or desktop.stem,
                        "source": "autostart",
                        "command": cmd or desktop.name,
                        "status": "Disabled" if (hidden or not enabled) else "Enabled",
                    }
                )
            except Exception:
                continue

    # 3. User systemd wants symlinks
    wants_dirs = [
        home / ".config" / "systemd" / "user" / "default.target.wants",
        home / ".config" / "systemd" / "user" / "graphical-session.target.wants",
    ]
    for wdir in wants_dirs:
        if not wdir.is_dir():
            continue
        for unit in sorted(wdir.iterdir()):
            _add(
                {
                    "name": unit.name,
                    "source": "systemd-user",
                    "command": f"systemctl --user start {unit.name}",
                    "status": "Enabled",
                }
            )

    return items


def _check_service_status(unit: str, scope: str) -> str:
    if scope == "process":
        if shutil.which("pgrep"):
            try:
                res = subprocess.run(
                    ["pgrep", "-x", unit],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=0.8,
                    check=False,
                )
                return "running" if res.returncode == 0 else "inactive"
            except Exception:
                return "unknown"
        return "unknown"

    if not shutil.which("systemctl"):
        return "unavailable"
    argv = ["systemctl", "--user", "is-active", unit] if scope == "user" else ["systemctl", "is-active", unit]
    try:
        res = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=0.8,
            check=False,
        )
        out = (res.stdout or "").strip().lower()
        return out if out else ("active" if res.returncode == 0 else "inactive")
    except Exception:
        return "unknown"


def read_juno_services() -> list[dict[str, str]]:
    """Query live status of key Juno OS and Debian system services."""
    out: list[dict[str, str]] = []
    for unit, scope, desc in KEY_JUNO_SERVICES:
        status = _check_service_status(unit, scope)
        out.append(
            {
                "name": unit.replace(".service", ""),
                "unit": unit,
                "scope": scope,
                "description": desc,
                "status": status,
            }
        )
    return out


def _basename_clean(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    return cleaned.replace("\\", "/").rsplit("/", 1)[-1].strip()


def extract_cmdline_basenames(
    cmdline: Sequence[str] | bytes | str | None,
) -> list[str]:
    """Extract non-flag argv basenames from `/proc/<pid>/cmdline` (NUL-delimited or sequence)."""
    if cmdline is None:
        return []
    tokens: list[str]
    if isinstance(cmdline, bytes):
        tokens = cmdline.decode("utf-8", errors="replace").split("\x00")
    elif isinstance(cmdline, str):
        tokens = cmdline.split("\x00") if "\x00" in cmdline else cmdline.split()
    else:
        tokens = [str(x) for x in cmdline]

    basenames: list[str] = []
    for tok in tokens:
        t = tok.strip()
        if not t or t.startswith("-"):
            continue
        base = _basename_clean(t)
        if base:
            basenames.append(base)
    return basenames


def _matches_protected_name(candidate: str) -> bool:
    if not candidate:
        return False
    if candidate in PROTECTED_PROCESS_NAMES:
        return True
    return any(fnmatch.fnmatchcase(candidate, pat) for pat in _PROTECTED_WILDCARD_PATTERNS)


def _read_proc_starttime(proc_dir: Path) -> int | None:
    """Read field 22 (`starttime` in clock ticks since boot) from `/proc/<pid>/stat`."""
    try:
        stat_raw = (proc_dir / "stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lp = stat_raw.find("(")
    rp = stat_raw.rfind(")")
    if lp < 0 or rp <= lp:
        return None
    after = stat_raw[rp + 2 :].split()
    if len(after) < 20:
        return None
    try:
        return int(after[19])
    except ValueError:
        return None


def is_protected_process(
    pid: int,
    name: str,
    uid: int,
    current_uid: int,
    self_pid: int,
    cmdline: Sequence[str] | bytes | str | None = None,
) -> bool:
    """Return True if terminating this process must be forbidden by End Task."""
    if pid <= 1 or pid == self_pid or pid == os.getppid():
        return True
    if uid != current_uid:
        return True
    candidates = [_basename_clean(name), *extract_cmdline_basenames(cmdline)]
    return any(_matches_protected_name(c) for c in candidates)


def terminate_process(
    pid: int,
    *,
    proc_root: Path = Path("/proc"),
) -> tuple[bool, str]:
    """Safely send SIGTERM to a user-owned, non-protected process without PID-reuse TOCTOU."""
    if not sys.platform.startswith("linux") and proc_root == Path("/proc"):
        return False, "Process termination is only available on Linux"
    try:
        target_pid = int(pid)
    except (TypeError, ValueError):
        return False, "Invalid PID"

    my_uid = os.getuid() if hasattr(os, "getuid") else 1000
    my_pid = os.getpid()
    if target_pid <= 1 or target_pid == my_pid or target_pid == os.getppid():
        return False, f"Refused to terminate protected PID {target_pid}"

    proc_dir = proc_root / str(target_pid)
    if not proc_dir.is_dir():
        return False, f"Process {target_pid} no longer exists"

    start_before = _read_proc_starttime(proc_dir)
    if start_before is None:
        return False, f"Process {target_pid} no longer exists"

    pidfd: int | None = None
    use_live_pidfd = (
        proc_root == Path("/proc")
        and hasattr(os, "pidfd_open")
        and hasattr(signal, "pidfd_send_signal")
    )
    if use_live_pidfd:
        try:
            pidfd = os.pidfd_open(target_pid, 0)
        except ProcessLookupError:
            return False, f"Process {target_pid} no longer exists"
        except PermissionError:
            return False, f"Permission denied for PID {target_pid}"
        except OSError:
            pidfd = None

    try:
        name = ""
        cmdline_raw = b""
        owner_uid = -1
        try:
            name = (proc_dir / "comm").read_text(encoding="utf-8", errors="replace").strip()
            if (proc_dir / "cmdline").is_file():
                cmdline_raw = (proc_dir / "cmdline").read_bytes()
            for line in (proc_dir / "status").read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Uid:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        owner_uid = int(parts[1])
                    break
        except OSError:
            return False, f"Cannot inspect PID {target_pid}"

        start_after = _read_proc_starttime(proc_dir)
        if start_after is None or start_after != start_before:
            return False, f"PID {target_pid} changed during inspection; refusing signal"

        if is_protected_process(
            target_pid,
            name,
            owner_uid,
            my_uid,
            my_pid,
            cmdline=cmdline_raw,
        ):
            return False, f"Protected or non-owned process: {name or target_pid}"

        try:
            if pidfd is not None:
                signal.pidfd_send_signal(pidfd, signal.SIGTERM)
            else:
                if _read_proc_starttime(proc_dir) != start_before:
                    return False, f"PID {target_pid} was reused before signal; aborted"
                os.kill(target_pid, signal.SIGTERM)
            return True, f"Sent SIGTERM to {name} (PID {target_pid})"
        except PermissionError:
            return False, f"Permission denied for PID {target_pid}"
        except ProcessLookupError:
            return False, f"Process {target_pid} already exited"
        except OSError as exc:
            return False, f"Failed to terminate PID {target_pid}: {exc}"
    finally:
        if pidfd is not None:
            try:
                os.close(pidfd)
            except OSError:
                pass


class SystemMonitorCollector:
    """Stateful `/proc` delta collector (CPU %, per-process CPU %, Disk MB/s, Net KB/s)."""

    def __init__(self) -> None:
        self._uid_map = _load_uid_map()
        self._cpu_model, self._cpu_cores = _read_cpu_model_and_cores()
        self._prev_overall: tuple[int, int] | None = None
        self._prev_cores: list[tuple[int, int]] = []
        self._prev_proc_ticks: dict[int, int] = {}
        self._prev_disk: tuple[int, int] | None = None
        self._prev_net: tuple[int, int] | None = None
        self._prev_ts: float = 0.0
        self._my_uid: int = os.getuid() if hasattr(os, "getuid") else 1000
        self._my_pid: int = os.getpid()

    def sample(self) -> dict[str, Any]:
        now = time.monotonic()
        dt = max(0.1, now - self._prev_ts) if self._prev_ts > 0 else 1.5

        # 1. CPU overall + per-core
        overall, per_core = _read_proc_stat_jiffies()
        cpu_pct = 0.0
        total_delta = 1
        if self._prev_overall is not None:
            dtot = overall[0] - self._prev_overall[0]
            didle = overall[1] - self._prev_overall[1]
            if dtot > 0:
                total_delta = dtot
                cpu_pct = round(max(0.0, min(100.0, ((dtot - didle) / dtot) * 100.0)), 1)
        core_pcts: list[float] = []
        if len(per_core) == len(self._prev_cores) and per_core:
            for (t1, i1), (t0, i0) in zip(per_core, self._prev_cores):
                dt_c = t1 - t0
                di_c = i1 - i0
                val = ((dt_c - di_c) / dt_c) * 100.0 if dt_c > 0 else 0.0
                core_pcts.append(round(max(0.0, min(100.0, val)), 1))
        else:
            core_pcts = [0.0 for _ in range(max(1, len(per_core) or self._cpu_cores))]
        self._prev_overall = overall
        self._prev_cores = per_core

        # Uptime & loadavg
        uptime_str = "00:00:00"
        if Path("/proc/uptime").is_file():
            try:
                sec = float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0])
                uptime_str = _format_uptime(sec)
            except Exception:
                pass
        load_str = "0.00, 0.00, 0.00"
        if Path("/proc/loadavg").is_file():
            try:
                lp = Path("/proc/loadavg").read_text(encoding="utf-8").split()[:3]
                if len(lp) == 3:
                    load_str = ", ".join(lp)
            except Exception:
                pass

        # 2. Memory + zram
        mem = _read_mem_and_zram()

        # 3. Disk space + I/O rates
        disk_total_gb = 0.0
        disk_used_gb = 0.0
        disk_free_gb = 0.0
        disk_pct = 0.0
        try:
            st = os.statvfs("/")
            total_b = st.f_blocks * st.f_frsize
            free_b = st.f_bavail * st.f_frsize
            used_b = max(0, total_b - (st.f_bfree * st.f_frsize))
            if total_b > 0:
                disk_total_gb = round(total_b / (1024 ** 3), 1)
                disk_used_gb = round(used_b / (1024 ** 3), 1)
                disk_free_gb = round(free_b / (1024 ** 3), 1)
                disk_pct = round((used_b / total_b) * 100.0, 1)
        except Exception:
            pass

        r_sec, w_sec = _read_disk_counters()
        read_mb_s = 0.0
        write_mb_s = 0.0
        if self._prev_disk is not None:
            dr = max(0, r_sec - self._prev_disk[0]) * 512.0
            dw = max(0, w_sec - self._prev_disk[1]) * 512.0
            read_mb_s = round((dr / (1024 * 1024)) / dt, 2)
            write_mb_s = round((dw / (1024 * 1024)) / dt, 2)
        self._prev_disk = (r_sec, w_sec)

        # 4. Network RX/TX rates
        iface, rx_b, tx_b = _read_net_counters()
        rx_kb_s = 0.0
        tx_kb_s = 0.0
        if self._prev_net is not None:
            rx_kb_s = round(max(0, rx_b - self._prev_net[0]) / 1024.0 / dt, 1)
            tx_kb_s = round(max(0, tx_b - self._prev_net[1]) / 1024.0 / dt, 1)
        self._prev_net = (rx_b, tx_b)

        # 5. Process list from /proc/[pid]
        processes, thread_total = self._sample_processes(total_delta)

        # 6. GPU telemetry (GPU 0 Intel UHD via DRM sysfs + GPU 1 NVIDIA via nvidia-smi)
        gpus = _read_gpu_list()

        self._prev_ts = now
        return {
            "cpu": {
                "pct": cpu_pct,
                "model": self._cpu_model,
                "cores": self._cpu_cores,
                "perCore": core_pcts,
                "uptime": uptime_str,
                "loadAvg": load_str,
                "processes": len(processes),
                "threads": thread_total,
            },
            "memory": mem,
            "disk": {
                "mount": "/",
                "usedGb": disk_used_gb,
                "freeGb": disk_free_gb,
                "totalGb": disk_total_gb,
                "pct": disk_pct,
                "readMbS": read_mb_s,
                "writeMbS": write_mb_s,
            },
            "network": {
                "interface": iface,
                "rxKbS": rx_kb_s,
                "txKbS": tx_kb_s,
                "rxTotalMb": round(rx_b / (1024 * 1024), 1),
                "txTotalMb": round(tx_b / (1024 * 1024), 1),
            },
            "gpus": gpus,
            "processes": processes,
        }

    def _sample_processes(self, total_jiffy_delta: int) -> tuple[list[dict[str, Any]], int]:
        proc_root = Path("/proc")
        if not proc_root.is_dir():
            return [], 0

        next_ticks: dict[int, int] = {}
        rows: list[dict[str, Any]] = []
        total_threads = 0
        ncpu = max(1, self._cpu_cores)

        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            try:
                stat_raw = (entry / "stat").read_text(encoding="utf-8", errors="replace")
                lp = stat_raw.find("(")
                rp = stat_raw.rfind(")")
                if lp < 0 or rp <= lp:
                    continue
                comm = stat_raw[lp + 1 : rp]
                after = stat_raw[rp + 2 :].split()
                if len(after) < 22:
                    continue
                state_code = after[0]
                utime = int(after[11])
                stime = int(after[12])
                num_threads = int(after[17])
                total_threads += max(1, num_threads)
                ticks = utime + stime
                next_ticks[pid] = ticks

                cpu_pct = 0.0
                if pid in self._prev_proc_ticks and total_jiffy_delta > 0:
                    dticks = max(0, ticks - self._prev_proc_ticks[pid])
                    cpu_pct = round(min(100.0 * ncpu, (dticks / total_jiffy_delta) * 100.0 * ncpu), 1)

                rss_kb = 0
                uid = -1
                status_raw = (entry / "status").read_text(encoding="utf-8", errors="replace")
                for line in status_raw.splitlines():
                    if line.startswith("VmRSS:"):
                        p = line.split()
                        if len(p) >= 2 and p[1].isdigit():
                            rss_kb = int(p[1])
                    elif line.startswith("Uid:"):
                        p = line.split()
                        if len(p) >= 2 and p[1].isdigit():
                            uid = int(p[1])

                cmdline_raw = b""
                try:
                    cmdline_raw = (entry / "cmdline").read_bytes()
                except OSError:
                    pass

                user = self._uid_map.get(uid, str(uid) if uid >= 0 else "root")
                protected = is_protected_process(
                    pid,
                    comm,
                    uid,
                    self._my_uid,
                    self._my_pid,
                    cmdline=cmdline_raw,
                )

                rows.append(
                    {
                        "pid": pid,
                        "name": comm,
                        "status": PROC_STATE_LABELS.get(state_code, state_code),
                        "cpu": cpu_pct,
                        "memMb": round(rss_kb / 1024.0, 1),
                        "user": user,
                        "protected": protected,
                    }
                )
            except (OSError, ValueError):
                continue

        self._prev_proc_ticks = next_ticks
        # Default sort by CPU desc then Memory desc; UI can re-sort by any column
        rows.sort(key=lambda r: (r["cpu"], r["memMb"]), reverse=True)
        return rows, total_threads
