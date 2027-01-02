"""Juno OS 1.0 Phase 6.2 — Hardware Telemetry, Wi-Fi, Bluetooth, Power, Local Share & Config APIs.

Registered on the single shared loopback FastAPI daemon (`juno-bridge-daemon`) ahead of
`vendor/juno_v2`'s SPA catch-all route. Strictly argv-only (`shell=False`), zero hardcoded
secrets, zero writes inside `vendor/juno_v2`, and strict internal Windows SSD isolation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import tomllib
from typing import Any
from urllib.parse import quote, unquote

VALID_JUNO_THEMES: tuple[str, ...] = (
    "paul",
    "warm",
    "golden",
    "far",
    "cool",
    "sill",
    "paris",
    "mirage",
    "lantern",
    "cherry",
    "glass_dynamic",
)
APP_THEME_TARGETS: tuple[str, ...] = ("shell", "terminal", "files", "monitor", "devifer")
CLOCK_SURFACES: tuple[str, ...] = ("glass", "blur", "transparent")
CLOCK_ORIENTATIONS: tuple[str, ...] = ("horizontal", "vertical")
POWER_PROFILES_MAP: dict[str, str] = {
    "power_saver": "power-saver",
    "power-saver": "power-saver",
    "balanced": "balanced",
    "performance": "performance",
}
BT_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
BT_AUDIO_PROFILES: frozenset[str] = frozenset(
    {
        "a2dp-sink",
        "a2dp-sink-sbc",
        "a2dp-sink-sbc_xq",
        "a2dp-sink-aac",
        "headset-head-unit",
        "headset-head-unit-msbc",
        "headset-head-unit-cvsd",
        "off",
    }
)
SAFE_BLOCK_DEV_RE = re.compile(r"^/dev/(sd[a-z][0-9]*|mmcblk[0-9]+(p[0-9]+)?)$")

DEFAULT_APP_THEMES_PATH = Path("~/.config/juno/app-themes.toml")
DEFAULT_CLOCK_WIDGET_PATH = Path("~/.config/juno/clock-widget.toml")

DEFAULT_CLOCK_WIDGET: dict[str, Any] = {
    "surface": "transparent",
    "borderEnabled": False,
    "borderWidthPx": 0.8,
    "borderOpacity": 22,
    "borderRadiusPx": 18,
    "fontFamily": "Inter",
    "orientation": "horizontal",
    "scale": 100,
    "xPct": 50.0,
    "yPct": 34.0,
    "locked": True,
    "showDate": True,
    "showSeconds": False,
}


def _expand(p: Path | str) -> Path:
    return Path(os.path.expanduser(str(p)))


def _run_argv(
    argv: list[str],
    *,
    timeout: float = 4.0,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> tuple[bool, str, str]:
    if not argv:
        return False, "", "empty command"
    if run_fn is None and shutil.which(argv[0]) is None:
        return False, "", f"{argv[0]} not installed"
    runner = run_fn or subprocess.run
    try:
        res = runner(
            argv,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.returncode == 0, (res.stdout or "").strip(), (res.stderr or "").strip()
    except Exception as exc:
        return False, "", str(exc)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def _read_int(path: Path) -> int | None:
    raw = _read_text(path)
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _escape_wifi_qr(val: str) -> str:
    """Escape special characters per ZXing Wi-Fi QR specification."""
    out = val
    for ch in ("\\", ";", ",", ":", '"'):
        out = out.replace(ch, "\\" + ch)
    return out


def build_wifi_qr_payload(ssid: str, password: str = "", security: str = "WPA") -> str:
    sec_u = (security or "").upper()
    if not password or sec_u in ("", "NONE", "OPEN", "--"):
        auth = "nopass"
    elif "WEP" in sec_u:
        auth = "WEP"
    else:
        auth = "WPA"
    s_esc = _escape_wifi_qr(ssid)
    p_esc = _escape_wifi_qr(password) if auth != "nopass" else ""
    return f"WIFI:T:{auth};S:{s_esc};P:{p_esc};;"


# =========================================================================
# 1. GPU Telemetry (GPU 0 Intel UHD via DRM sysfs + GPU 1 NVIDIA via nvidia-smi)
# =========================================================================


def _read_intel_drm_gpus(drm_root: Path = Path("/sys/class/drm")) -> list[dict[str, Any]]:
    if not drm_root.is_dir():
        return []
    gpus: list[dict[str, Any]] = []
    cards = sorted(
        (p for p in drm_root.iterdir() if p.name.startswith("card") and "-" not in p.name),
        key=lambda p: p.name,
    )
    for card in cards:
        dev = card / "device"
        vendor = _read_text(dev / "vendor").lower()
        if vendor != "0x8086":
            continue
        cur_mhz = _read_int(card / "gt_act_freq_mhz") or _read_int(card / "gt_cur_freq_mhz") or 0
        min_mhz = _read_int(card / "gt_min_freq_mhz") or _read_int(card / "gt_RPn_freq_mhz") or 0
        max_mhz = _read_int(card / "gt_max_freq_mhz") or _read_int(card / "gt_RP0_freq_mhz") or 0

        # Derive busy % from frequency headroom when PMU busy counter is absent
        util_pct = 0.0
        if max_mhz > min_mhz and cur_mhz >= min_mhz:
            util_pct = round(max(0.0, min(100.0, ((cur_mhz - min_mhz) / (max_mhz - min_mhz)) * 100.0)), 1)

        temp_c: float | None = None
        hwmon_root = dev / "hwmon"
        if hwmon_root.is_dir():
            for hm in sorted(hwmon_root.iterdir()):
                t_raw = _read_int(hm / "temp1_input")
                if t_raw is not None and t_raw > 0:
                    temp_c = round(t_raw / 1000.0, 1)
                    break

        driver = "i915"
        uevent = _read_text(dev / "uevent")
        for line in uevent.splitlines():
            if line.startswith("DRIVER="):
                driver = line.split("=", 1)[1].strip() or "i915"
                break

        dev_id = _read_text(dev / "device").lower()
        name = _read_text(dev / "label") or "Intel UHD Graphics"
        if dev_id and name == "Intel UHD Graphics":
            name = f"Intel UHD Graphics ({dev_id})"

        gpus.append(
            {
                "id": f"intel-{card.name}",
                "vendor": "intel",
                "name": name,
                "driver": driver,
                "card": card.name,
                "utilizationPct": util_pct,
                "clockMhz": cur_mhz,
                "maxClockMhz": max_mhz,
                "vramUsedMb": None,
                "vramTotalMb": None,
                "tempC": temp_c,
                "powerW": None,
            }
        )
    return gpus


def _read_nvidia_smi_gpus(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    ok, out, _ = _run_argv(
        [
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.current.graphics",
            "--format=csv,noheader,nounits",
        ],
        timeout=2.0,
        run_fn=run_fn,
    )
    if not ok or not out:
        return []
    gpus: list[dict[str, Any]] = []
    for idx, line in enumerate(out.splitlines()):
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue

        def _f(val: str) -> float | None:
            if not val or val.upper() in ("N/A", "[N/A]", "[NOT SUPPORTED]"):
                return None
            try:
                return round(float(val), 1)
            except ValueError:
                return None

        gpus.append(
            {
                "id": f"nvidia-{idx}",
                "vendor": "nvidia",
                "name": parts[0] or "NVIDIA GPU",
                "driver": "nvidia",
                "card": f"nvidia{idx}",
                "utilizationPct": _f(parts[1]) or 0.0,
                "vramUsedMb": _f(parts[2]),
                "vramTotalMb": _f(parts[3]),
                "tempC": _f(parts[4]),
                "powerW": _f(parts[5]) if len(parts) > 5 else None,
                "clockMhz": int(_f(parts[6]) or 0) if len(parts) > 6 else None,
                "maxClockMhz": None,
            }
        )
    return gpus


def read_gpu_telemetry(
    *,
    drm_root: Path = Path("/sys/class/drm"),
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Return ordered detected GPUs (GPU 0 Intel UHD, GPU 1 NVIDIA RTX 4050 when present)."""
    intel = _read_intel_drm_gpus(drm_root=drm_root)
    nvidia = _read_nvidia_smi_gpus(run_fn=run_fn)
    combined = [*intel, *nvidia]
    for i, gpu in enumerate(combined):
        gpu["index"] = i
        gpu["slot"] = f"GPU {i}"
    return {
        "ok": True,
        "count": len(combined),
        "hybrid": bool(intel and nvidia),
        "gpus": combined,
    }


# =========================================================================
# 2. Wi-Fi API (`nmcli`)
# =========================================================================


def _split_nmcli_terse(line: str) -> list[str]:
    """Split `nmcli -t` colon-delimited line honoring `\\:` escapes."""
    fields: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            fields.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    fields.append("".join(buf))
    return fields


def _freq_to_band(freq_str: str) -> str:
    m = re.search(r"(\d+)", freq_str or "")
    if not m:
        return ""
    mhz = int(m.group(1))
    if mhz >= 5900:
        return "6 GHz"
    if mhz >= 4900:
        return "5 GHz"
    if mhz >= 2400:
        return "2.4 GHz"
    return ""


def _saved_wifi_connections(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, bool]:
    ok, out, _ = _run_argv(
        ["nmcli", "-t", "-f", "NAME,TYPE,AUTOCONNECT", "connection", "show"],
        run_fn=run_fn,
    )
    saved: dict[str, bool] = {}
    if not ok:
        return saved
    for line in out.splitlines():
        cols = _split_nmcli_terse(line)
        if len(cols) >= 3 and "wireless" in cols[1].lower():
            saved[cols[0]] = cols[2].strip().lower() in ("yes", "true", "1")
    return saved


def _active_wifi_device(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> tuple[str, str]:
    ok, out, _ = _run_argv(
        ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"],
        run_fn=run_fn,
    )
    if not ok:
        return "", ""
    fallback_dev = ""
    for line in out.splitlines():
        cols = _split_nmcli_terse(line)
        if len(cols) >= 4 and cols[1].lower() == "wifi":
            if not fallback_dev:
                fallback_dev = cols[0]
            if cols[2].lower() == "connected":
                return cols[0], cols[3]
    return fallback_dev, ""


def wifi_scan(
    *,
    rescan: bool = False,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    ok_rad, rad_out, _ = _run_argv(["nmcli", "radio", "wifi"], run_fn=run_fn)
    enabled = rad_out.strip().lower() == "enabled" if ok_rad else False
    if not enabled:
        return {"ok": True, "enabled": False, "networks": []}

    argv = [
        "nmcli",
        "-t",
        "-f",
        "IN-USE,SSID,SIGNAL,SECURITY,FREQ,RATE,BSSID",
        "device",
        "wifi",
        "list",
    ]
    if rescan:
        argv.extend(["--rescan", "yes"])
    ok, out, err = _run_argv(argv, timeout=8.0, run_fn=run_fn)
    if not ok:
        return {"ok": False, "enabled": enabled, "networks": [], "error": err}

    saved = _saved_wifi_connections(run_fn=run_fn)
    by_ssid: dict[str, dict[str, Any]] = {}
    for line in out.splitlines():
        cols = _split_nmcli_terse(line)
        if len(cols) < 4:
            continue
        in_use = cols[0].strip() == "*"
        ssid = cols[1].strip()
        if not ssid:
            continue
        try:
            signal = max(0, min(100, int(cols[2].strip() or "0")))
        except ValueError:
            signal = 0
        sec = cols[3].strip()
        if sec in ("", "--"):
            sec = "Open"
        freq = cols[4].strip() if len(cols) > 4 else ""
        rate = cols[5].strip() if len(cols) > 5 else ""
        bssid = cols[6].strip() if len(cols) > 6 else ""

        entry = {
            "ssid": ssid,
            "signal": signal,
            "security": sec,
            "secured": sec != "Open",
            "active": in_use,
            "saved": ssid in saved,
            "autoconnect": saved.get(ssid, False),
            "freq": freq,
            "band": _freq_to_band(freq),
            "rate": rate,
            "bssid": bssid,
        }
        prev = by_ssid.get(ssid)
        if prev is None or entry["active"] or (not prev["active"] and entry["signal"] > prev["signal"]):
            by_ssid[ssid] = entry

    networks = sorted(
        by_ssid.values(),
        key=lambda n: (not n["active"], not n["saved"], -n["signal"], n["ssid"].lower()),
    )
    return {"ok": True, "enabled": True, "networks": networks}


def wifi_set_radio(
    enabled: bool,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    ok, _, err = _run_argv(
        ["nmcli", "radio", "wifi", "on" if enabled else "off"],
        run_fn=run_fn,
    )
    return {"ok": ok, "enabled": bool(enabled), "error": err if not ok else ""}


def wifi_connect(
    ssid: str,
    *,
    password: str = "",
    autoconnect: bool = True,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    clean_ssid = (ssid or "").strip()
    if not clean_ssid or "\n" in clean_ssid or "\r" in clean_ssid:
        return {"ok": False, "error": "Invalid SSID"}
    argv = ["nmcli", "device", "wifi", "connect", clean_ssid]
    if password:
        argv.extend(["password", password])
    ok, out, err = _run_argv(argv, timeout=18.0, run_fn=run_fn)
    if ok:
        _run_argv(
            [
                "nmcli",
                "connection",
                "modify",
                "id",
                clean_ssid,
                "connection.autoconnect",
                "yes" if autoconnect else "no",
            ],
            run_fn=run_fn,
        )
    return {"ok": ok, "ssid": clean_ssid, "message": out if ok else (err or "Connection failed")}


def wifi_disconnect(
    device: str = "",
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    dev = (device or "").strip()
    if not dev:
        dev, _ = _active_wifi_device(run_fn=run_fn)
    if not dev:
        return {"ok": False, "error": "No active Wi-Fi device"}
    ok, out, err = _run_argv(["nmcli", "device", "disconnect", dev], run_fn=run_fn)
    return {"ok": ok, "device": dev, "message": out if ok else err}


def wifi_forget(
    ssid: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    clean_ssid = (ssid or "").strip()
    if not clean_ssid:
        return {"ok": False, "error": "SSID required"}
    ok, out, err = _run_argv(["nmcli", "connection", "delete", "id", clean_ssid], run_fn=run_fn)
    return {"ok": ok, "ssid": clean_ssid, "message": out if ok else err}


def wifi_properties(
    ssid: str = "",
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    dev, active_ssid = _active_wifi_device(run_fn=run_fn)
    target_ssid = (ssid or active_ssid).strip()
    props: dict[str, Any] = {
        "ok": True,
        "ssid": target_ssid,
        "device": dev,
        "ip4": "",
        "gateway": "",
        "dns": "",
        "mac": "",
        "band": "",
        "speed": "",
        "security": "",
        "autoconnect": False,
    }
    if dev:
        ok, out, _ = _run_argv(
            ["nmcli", "-t", "-f", "GENERAL.HWADDR,IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device", "show", dev],
            run_fn=run_fn,
        )
        if ok:
            for line in out.splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k = k.strip().upper()
                v = v.strip()
                if k.startswith("GENERAL.HWADDR") and not props["mac"]:
                    props["mac"] = v
                elif k.startswith("IP4.ADDRESS") and not props["ip4"]:
                    props["ip4"] = v.split("/", 1)[0]
                elif k.startswith("IP4.GATEWAY") and not props["gateway"]:
                    props["gateway"] = v
                elif k.startswith("IP4.DNS") and not props["dns"]:
                    props["dns"] = v
    if target_ssid:
        scan = wifi_scan(rescan=False, run_fn=run_fn)
        match = next((n for n in scan.get("networks", []) if n["ssid"] == target_ssid), None)
        if match:
            props["band"] = match.get("band") or ""
            props["speed"] = match.get("rate") or ""
            props["security"] = match.get("security") or ""
            props["autoconnect"] = bool(match.get("autoconnect", False))
            props["signal"] = match.get("signal", 0)
    return props


def wifi_share_credentials(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Return active Wi-Fi SSID, password (on-demand from NetworkManager), and local QR payload."""
    _, active_ssid = _active_wifi_device(run_fn=run_fn)
    if not active_ssid:
        return {"ok": False, "error": "Not connected to a Wi-Fi network"}
    ok_psk, psk_out, _ = _run_argv(
        [
            "nmcli",
            "-s",
            "-g",
            "802-11-wireless-security.psk",
            "connection",
            "show",
            "id",
            active_ssid,
        ],
        run_fn=run_fn,
    )
    ok_km, km_out, _ = _run_argv(
        [
            "nmcli",
            "-g",
            "802-11-wireless-security.key-mgmt",
            "connection",
            "show",
            "id",
            active_ssid,
        ],
        run_fn=run_fn,
    )
    password = psk_out.strip() if ok_psk else ""
    km = (km_out.strip().upper() if ok_km else "") or ("WPA" if password else "NONE")
    security = "WPA" if ("WPA" in km or "SAE" in km or password) else "Open"
    return {
        "ok": True,
        "ssid": active_ssid,
        "security": security,
        "password": password,
        "wifiQrPayload": build_wifi_qr_payload(active_ssid, password, security),
    }


# =========================================================================
# 3. Bluetooth & Connected Devices API (strict Windows SSD isolation)
# =========================================================================


def _parse_bt_device_list(raw: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in (raw or "").splitlines():
        m = re.match(r"^Device\s+([0-9A-Fa-f:]{17})\s+(.*)$", line.strip())
        if m:
            out.append((m.group(1).upper(), m.group(2).strip() or m.group(1).upper()))
    return out


def _parse_bt_info(raw: str) -> dict[str, Any]:
    info: dict[str, Any] = {
        "name": "",
        "icon": "bluetooth",
        "paired": False,
        "connected": False,
        "trusted": False,
        "batteryPct": None,
    }
    for line in (raw or "").splitlines():
        s = line.strip()
        if s.startswith("Name:"):
            info["name"] = s.split(":", 1)[1].strip()
        elif s.startswith("Icon:"):
            info["icon"] = s.split(":", 1)[1].strip().lower()
        elif s.startswith("Paired:"):
            info["paired"] = s.split(":", 1)[1].strip().lower() == "yes"
        elif s.startswith("Connected:"):
            info["connected"] = s.split(":", 1)[1].strip().lower() == "yes"
        elif s.startswith("Trusted:"):
            info["trusted"] = s.split(":", 1)[1].strip().lower() == "yes"
        elif s.startswith("Battery Percentage:"):
            m = re.search(r"\((\d+)\)", s)
            if m:
                info["batteryPct"] = max(0, min(100, int(m.group(1))))
    return info


def bluetooth_status(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    ok_show, show_out, _ = _run_argv(["bluetoothctl", "show"], timeout=2.5, run_fn=run_fn)
    if not ok_show or "No default controller" in show_out:
        return {
            "ok": True,
            "availableAdapter": False,
            "powered": False,
            "discovering": False,
            "connected": [],
            "paired": [],
            "available": [],
        }
    powered = "Powered: yes" in show_out
    discovering = "Discovering: yes" in show_out

    _, all_raw, _ = _run_argv(["bluetoothctl", "devices"], timeout=2.5, run_fn=run_fn)
    connected: list[dict[str, Any]] = []
    paired: list[dict[str, Any]] = []
    available: list[dict[str, Any]] = []

    deadline = time.monotonic() + 6.0
    for mac, fallback_name in _parse_bt_device_list(all_raw)[:32]:
        if time.monotonic() >= deadline:
            break
        ok_i, info_raw, _ = _run_argv(["bluetoothctl", "info", mac], timeout=1.5, run_fn=run_fn)
        parsed = _parse_bt_info(info_raw) if ok_i else {}
        item = {
            "mac": mac,
            "name": parsed.get("name") or fallback_name,
            "icon": parsed.get("icon") or "bluetooth",
            "connected": bool(parsed.get("connected", False)),
            "paired": bool(parsed.get("paired", False)),
            "trusted": bool(parsed.get("trusted", False)),
            "batteryPct": parsed.get("batteryPct"),
        }
        if item["connected"]:
            connected.append(item)
        elif item["paired"]:
            paired.append(item)
        else:
            available.append(item)

    return {
        "ok": True,
        "availableAdapter": True,
        "powered": powered,
        "discovering": discovering,
        "connected": connected,
        "paired": paired,
        "available": available,
    }


def bluetooth_set_power(
    enabled: bool,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    ok, out, err = _run_argv(
        ["bluetoothctl", "power", "on" if enabled else "off"],
        timeout=3.0,
        run_fn=run_fn,
    )
    return {"ok": ok, "powered": bool(enabled), "message": out if ok else err}


def bluetooth_scan(
    seconds: int = 5,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    dur = max(2, min(12, int(seconds)))
    ok, _, err = _run_argv(
        ["bluetoothctl", "--timeout", str(dur), "scan", "on"],
        timeout=float(dur + 2),
        run_fn=run_fn,
    )
    st = bluetooth_status(run_fn=run_fn)
    st["scanOk"] = ok
    if err and not ok:
        st["scanError"] = err
    return st


def bluetooth_device_action(
    mac: str,
    action: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    clean_mac = (mac or "").strip().upper()
    act = (action or "").strip().lower()
    if not BT_MAC_RE.match(clean_mac):
        return {"ok": False, "error": "Invalid Bluetooth MAC address"}
    if act not in ("pair", "connect", "disconnect", "remove", "trust"):
        return {"ok": False, "error": f"Unsupported action: {act}"}
    ok, out, err = _run_argv(["bluetoothctl", act, clean_mac], timeout=12.0, run_fn=run_fn)
    return {"ok": ok, "mac": clean_mac, "action": act, "message": out if ok else err}


def bluetooth_set_audio_profile(
    mac: str,
    profile: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    clean_mac = (mac or "").strip().upper()
    prof = (profile or "").strip().lower()
    if not BT_MAC_RE.match(clean_mac):
        return {"ok": False, "error": "Invalid Bluetooth MAC address"}
    if prof not in BT_AUDIO_PROFILES:
        return {"ok": False, "error": f"Unsupported audio profile: {prof}"}
    card = "bluez_card." + clean_mac.replace(":", "_")
    ok, out, err = _run_argv(["pactl", "set-card-profile", card, prof], timeout=3.0, run_fn=run_fn)
    return {"ok": ok, "card": card, "profile": prof, "message": out if ok else err}


def _is_udisks_ignored(
    dev_path: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> bool:
    ok, out, _ = _run_argv(
        ["udevadm", "info", "--query=property", f"--name={dev_path}"],
        timeout=1.5,
        run_fn=run_fn,
    )
    if not ok:
        return False
    for line in out.splitlines():
        if line.strip() == "UDISKS_IGNORE=1":
            return True
    return False


def list_removable_usb_drives(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    check_udev: bool = True,
) -> list[dict[str, Any]]:
    """Return ONLY removable USB/external drives, strictly keeping internal Windows SSD hidden."""
    ok, out, _ = _run_argv(
        [
            "lsblk",
            "-J",
            "-o",
            "NAME,PATH,LABEL,SIZE,MOUNTPOINT,TRAN,RM,HOTPLUG,FSTYPE,MODEL",
        ],
        timeout=2.5,
        run_fn=run_fn,
    )
    if not ok or not out:
        return []
    try:
        parsed = json.loads(out)
    except Exception:
        return []

    drives: list[dict[str, Any]] = []
    for dev in parsed.get("blockdevices", []) or []:
        tran = str(dev.get("tran") or "").strip().lower()
        rm = bool(dev.get("rm"))
        hotplug = bool(dev.get("hotplug"))
        # Strict internal Windows SSD isolation: must be USB or hotplug-removable
        if tran != "usb" and not (rm and hotplug):
            continue
        parent_path = str(dev.get("path") or f"/dev/{dev.get('name', '')}")
        model = str(dev.get("model") or dev.get("label") or dev.get("name") or "USB Drive").strip()
        children = dev.get("children") or [dev]
        # Never expose ANY partition on the active Juno OS boot disk (e.g. Seagate USB HDD running /)
        protected_mounts = {"/", "/boot", "/boot/efi", "/home"}
        if str(dev.get("mountpoint") or "").strip() in protected_mounts or any(
            str(p.get("mountpoint") or "").strip() in protected_mounts for p in children
        ):
            continue
        for part in children:
            mp = str(part.get("mountpoint") or "").strip()
            if mp in protected_mounts:
                continue
            part_path = str(part.get("path") or f"/dev/{part.get('name', '')}")
            if not SAFE_BLOCK_DEV_RE.match(part_path):
                continue
            if check_udev and _is_udisks_ignored(part_path, run_fn=run_fn):
                continue
            drives.append(
                {
                    "name": str(part.get("label") or model or part.get("name") or "USB Volume").strip(),
                    "device": part_path,
                    "parent": parent_path,
                    "size": str(part.get("size") or ""),
                    "fstype": str(part.get("fstype") or ""),
                    "mountpoint": mp,
                    "transport": tran or "removable",
                    "mounted": bool(mp),
                }
            )
    return drives


def safe_eject_usb_drive(
    device: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    clean = (device or "").strip()
    if not SAFE_BLOCK_DEV_RE.match(clean):
        return {"ok": False, "error": "Invalid or unsafe block device path"}
    # Verify target is actually in the safe removable USB drives list (never ejects internal SSD or /)
    allowed = list_removable_usb_drives(run_fn=run_fn, check_udev=True)
    match = next((d for d in allowed if d["device"] == clean), None)
    if match is None:
        return {"ok": False, "error": "Device is not an ejectable external USB drive"}
    ok_u, out_u, err_u = _run_argv(["udisksctl", "unmount", "-b", clean], timeout=8.0, run_fn=run_fn)
    if not ok_u and match.get("mounted"):
        return {"ok": False, "device": clean, "error": err_u or "Unmount failed"}
    parent = match.get("parent") or clean
    ok_p, out_p, err_p = _run_argv(["udisksctl", "power-off", "-b", parent], timeout=8.0, run_fn=run_fn)
    return {
        "ok": ok_p or ok_u,
        "device": clean,
        "parent": parent,
        "message": (out_p or out_u or "Safe to remove") if (ok_p or ok_u) else (err_p or err_u),
    }


def list_connected_devices(
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    input_devices_path: Path = Path("/proc/bus/input/devices"),
) -> dict[str, Any]:
    """Return Audio outputs, Input peripherals, and Removable USB drives."""
    audio: list[dict[str, Any]] = []
    ok_a, out_a, _ = _run_argv(["pactl", "list", "short", "sinks"], timeout=2.0, run_fn=run_fn)
    if ok_a and out_a:
        for line in out_a.splitlines():
            cols = line.split("\t")
            if len(cols) >= 2:
                audio.append(
                    {
                        "id": cols[0].strip(),
                        "name": cols[1].strip(),
                        "state": cols[4].strip() if len(cols) > 4 else "IDLE",
                    }
                )

    inputs: list[dict[str, Any]] = []
    if input_devices_path.is_file():
        try:
            cur_name = ""
            for line in input_devices_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("N: Name="):
                    cur_name = line.split("=", 1)[1].strip().strip('"')
                elif line.startswith("H: Handlers=") and cur_name:
                    handlers = line.split("=", 1)[1].strip()
                    if any(tok in handlers for tok in ("kbd", "mouse", "js", "event")):
                        kind = "keyboard" if "kbd" in handlers else ("mouse" if "mouse" in handlers else "input")
                        if not any(i["name"] == cur_name for i in inputs):
                            inputs.append({"name": cur_name, "kind": kind})
                    cur_name = ""
        except OSError:
            pass

    usb = list_removable_usb_drives(run_fn=run_fn)
    return {
        "ok": True,
        "audio": audio[:12],
        "input": inputs[:16],
        "usb": usb,
    }


# =========================================================================
# 4. Power & Battery Telemetry
# =========================================================================


def read_power_telemetry(
    *,
    power_supply_root: Path = Path("/sys/class/power_supply"),
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    pct: int | None = None
    status = "unknown"
    ac_online: bool | None = None
    time_remaining_mins: int | None = None
    power_watts: float | None = None
    has_battery = False

    if power_supply_root.is_dir():
        for entry in sorted(power_supply_root.iterdir()):
            ptype = _read_text(entry / "type").lower()
            if ptype == "mains" or entry.name.upper().startswith(("AC", "ADP")):
                val = _read_int(entry / "online")
                if val is not None:
                    ac_online = val == 1
            elif not has_battery and (ptype == "battery" or entry.name.upper().startswith("BAT")):
                has_battery = True
                cap = _read_int(entry / "capacity")
                if cap is not None:
                    pct = max(0, min(100, cap))
                raw_st = _read_text(entry / "status").lower()
                if raw_st in ("charging", "discharging", "full", "not charging"):
                    status = "charging" if raw_st == "charging" else (
                        "full" if raw_st in ("full", "not charging") else "discharging"
                    )
                energy_now = _read_int(entry / "energy_now")
                energy_full = _read_int(entry / "energy_full")
                power_now = _read_int(entry / "power_now")
                if energy_now is not None and power_now is not None and power_now > 0:
                    power_watts = round(power_now / 1_000_000.0, 1)
                    if status == "discharging":
                        time_remaining_mins = max(1, int((energy_now / power_now) * 60))
                    elif status == "charging" and energy_full is not None and energy_full > energy_now:
                        time_remaining_mins = max(1, int(((energy_full - energy_now) / power_now) * 60))
                else:
                    charge_now = _read_int(entry / "charge_now")
                    charge_full = _read_int(entry / "charge_full")
                    current_now = _read_int(entry / "current_now")
                    if charge_now is not None and current_now is not None and current_now > 0:
                        if status == "discharging":
                            time_remaining_mins = max(1, int((charge_now / current_now) * 60))
                        elif status == "charging" and charge_full is not None and charge_full > charge_now:
                            time_remaining_mins = max(1, int(((charge_full - charge_now) / current_now) * 60))

    ok_p, prof_out, _ = _run_argv(["powerprofilesctl", "get"], timeout=1.5, run_fn=run_fn)
    raw_prof = prof_out.strip().lower() if ok_p else "balanced"
    profile = "power_saver" if raw_prof in ("power-saver", "power_saver") else (
        "performance" if raw_prof == "performance" else "balanced"
    )

    time_label = ""
    if time_remaining_mins is not None:
        hrs, mins = divmod(time_remaining_mins, 60)
        if hrs > 0:
            time_label = f"{hrs}h {mins:02d}m"
        else:
            time_label = f"{mins}m"

    return {
        "ok": True,
        "hasBattery": has_battery,
        "percentage": pct if pct is not None else 100,
        "status": status if has_battery else ("full" if ac_online else "unknown"),
        "charging": status == "charging",
        "low": bool(has_battery and pct is not None and pct <= 20 and status != "charging"),
        "acOnline": ac_online,
        "timeRemainingMins": time_remaining_mins,
        "timeRemainingLabel": time_label,
        "powerWatts": power_watts,
        "profile": profile,
    }


def set_power_profile(
    profile: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    key = (profile or "").strip().lower()
    if key not in POWER_PROFILES_MAP:
        return {"ok": False, "error": f"Invalid power profile: {profile}"}
    cli_val = POWER_PROFILES_MAP[key]
    canonical = "power_saver" if cli_val == "power-saver" else cli_val
    ok, _, err = _run_argv(["powerprofilesctl", "set", cli_val], timeout=2.0, run_fn=run_fn)
    return {
        "ok": ok,
        "profile": canonical,
        "message": "" if ok else err,
    }


# =========================================================================
# 5. Ephemeral Local LAN File Sharing & Bluetooth Send Hook
# =========================================================================


def _detect_local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


class EphemeralLanShareManager:
    """User-triggered ephemeral LAN file-drop HTTP server (zero idle server until started)."""

    def __init__(self, drop_dir: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._token: str = ""
        self._port: int = 0
        self._ip: str = ""
        self._shared_files: list[Path] = []
        self._drop_dir = drop_dir or (_expand("~/Downloads") / "JunoShare")

    def status(self) -> dict[str, Any]:
        with self._lock:
            active = self._server is not None
            url = f"http://{self._ip}:{self._port}/{self._token}/" if active else ""
            return {
                "ok": True,
                "active": active,
                "url": url,
                "port": self._port if active else 0,
                "dropDir": str(self._drop_dir),
                "sharedFiles": [str(p) for p in self._shared_files] if active else [],
            }

    @staticmethod
    def _is_shareable_path(resolved: Path) -> bool:
        """Reject sensitive OS system roots while allowing user files and temp paths."""
        blocked_roots = ("/etc", "/proc", "/sys", "/dev", "/boot", "/root", "/usr", "/bin", "/sbin", "/lib", "/lib64")
        posix = resolved.as_posix()
        for root in blocked_roots:
            if posix == root or posix.startswith(root + "/"):
                return False
        return resolved.is_file()

    def start(self, file_paths: list[str] | None = None, *, bind_host: str = "0.0.0.0") -> dict[str, Any]:
        self.stop()
        validated: list[Path] = []
        for raw in file_paths or []:
            if not isinstance(raw, str) or "\x00" in raw:
                continue
            try:
                resolved = _expand(raw).resolve()
            except OSError:
                continue
            if self._is_shareable_path(resolved):
                validated.append(resolved)

        self._drop_dir.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(12)
        mgr = self

        class _ShareHandler(BaseHTTPRequestHandler):
            def log_message(self, _fmt: str, *_args: Any) -> None:
                return

            def _check_prefix(self) -> str | None:
                prefix = f"/{token}/"
                if self.path == f"/{token}":
                    return ""
                if self.path.startswith(prefix):
                    return self.path[len(prefix) :]
                self.send_error(404)
                return None

            def do_GET(self) -> None:
                rel = self._check_prefix()
                if rel is None:
                    return
                if not rel:
                    links = "".join(
                        f'<li><a href="download/{idx}/{quote(p.name)}">{html.escape(p.name)}</a></li>'
                        for idx, p in enumerate(mgr._shared_files)
                    )
                    page = (
                        "<!doctype html><html><head><meta charset='utf-8'>"
                        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                        "<title>Juno Share</title>"
                        "<style>body{font-family:system-ui,sans-serif;background:#0e1030;color:#eef2ff;"
                        "max-width:480px;margin:28px auto;padding:20px;}a{color:#b6c0ff;}"
                        "input,button{margin-top:10px;padding:8px 12px;border-radius:10px;border:1px solid #5a5fd6;"
                        "background:#181b4a;color:#eef2ff;}</style></head><body>"
                        "<h2>Juno Local Share</h2>"
                        + (f"<ul>{links}</ul>" if links else "")
                        + "<form method='post' enctype='application/octet-stream'>"
                        "<p>Drop a file into this Juno PC:</p>"
                        "<input id='f' type='file'><br><button type='button' onclick='send()'>Send File</button>"
                        "<p id='st'></p></form><script>"
                        "async function send(){const i=document.getElementById('f');if(!i.files.length)return;"
                        "const f=i.files[0];const r=await fetch('upload/'+encodeURIComponent(f.name),"
                        "{method:'POST',body:f});document.getElementById('st').textContent=r.ok?'Sent!':'Failed';}"
                        "</script></body></html>"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(page)))
                    self.end_headers()
                    self.wfile.write(page)
                    return

                if rel.startswith("download/"):
                    parts = rel.split("/", 2)
                    if len(parts) >= 2 and parts[1].isdigit():
                        idx = int(parts[1])
                        if 0 <= idx < len(mgr._shared_files):
                            target = mgr._shared_files[idx]
                            try:
                                st_size = target.stat().st_size
                                fh = target.open("rb")
                            except OSError:
                                self.send_error(404)
                                return
                            safe_disp = re.sub(r'["\\\r\n]', "_", target.name)
                            self.send_response(200)
                            self.send_header("Content-Type", "application/octet-stream")
                            self.send_header("Content-Disposition", f'attachment; filename="{safe_disp}"')
                            self.send_header("Content-Length", str(st_size))
                            self.end_headers()
                            try:
                                with fh:
                                    shutil.copyfileobj(fh, self.wfile, length=65536)
                            except OSError:
                                pass
                            return
                self.send_error(404)

            def do_POST(self) -> None:
                rel = self._check_prefix()
                if rel is None or not rel.startswith("upload/"):
                    self.send_error(404)
                    return
                raw_name = unquote(rel[len("upload/") :].split("?", 1)[0])
                if (
                    not raw_name
                    or "/" in raw_name
                    or "\\" in raw_name
                    or "\x00" in raw_name
                    or raw_name in (".", "..")
                    or ".." in raw_name
                ):
                    self.send_error(400)
                    return
                safe_name = Path(raw_name).name
                if not safe_name or safe_name != raw_name:
                    self.send_error(400)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self.send_error(400)
                    return
                if length <= 0 or length > 64 * 1024 * 1024:
                    self.send_error(413)
                    return
                data = self.rfile.read(length)
                dest = (mgr._drop_dir / safe_name).resolve()
                try:
                    dest.relative_to(mgr._drop_dir.resolve())
                except ValueError:
                    self.send_error(400)
                    return
                dest.write_bytes(data)
                resp = json.dumps({"ok": True, "saved": dest.name}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        server = ThreadingHTTPServer((bind_host, 0), _ShareHandler)
        port = int(server.server_address[1])
        ip = "127.0.0.1" if bind_host == "127.0.0.1" else _detect_local_lan_ip()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        with self._lock:
            self._server = server
            self._thread = thread
            self._token = token
            self._port = port
            self._ip = ip
            self._shared_files = validated
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            srv = self._server
            self._server = None
            self._thread = None
            self._token = ""
            self._port = 0
            self._shared_files = []
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        return self.status()


def send_file_via_bluetooth(
    file_path: str,
    *,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    target = _expand(file_path)
    if not target.is_file():
        return {"ok": False, "error": "File not found"}
    if shutil.which("blueman-sendto") is not None or run_fn is not None:
        if run_fn is not None:
            ok, out, err = _run_argv(["blueman-sendto", str(target.resolve())], run_fn=run_fn)
            return {"ok": ok, "message": out if ok else err}
        try:
            subprocess.Popen(
                ["blueman-sendto", str(target.resolve())],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return {"ok": True, "message": f"Opened Bluetooth send for {target.name}"}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "blueman-sendto is not installed"}


# =========================================================================
# 6. Config Persistence (`~/.config/juno/app-themes.toml` & `clock-widget.toml`)
# =========================================================================


def _toml_val(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    esc = str(val).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{esc}"'


def load_app_theme_overrides(path: Path | None = None) -> dict[str, str]:
    target = _expand(path or DEFAULT_APP_THEMES_PATH)
    result = {app: "follow" for app in APP_THEME_TARGETS}
    if not target.is_file():
        return result
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return result
    sec = data.get("app_themes", {}) if isinstance(data, dict) else {}
    if isinstance(sec, dict):
        for app in APP_THEME_TARGETS:
            val = str(sec.get(app, "follow")).strip().lower()
            if val == "follow" or val in VALID_JUNO_THEMES:
                result[app] = val
    return result


def save_app_theme_overrides(
    patch: Mapping[str, Any],
    path: Path | None = None,
) -> dict[str, str]:
    target = _expand(path or DEFAULT_APP_THEMES_PATH)
    current = load_app_theme_overrides(target)
    for app in APP_THEME_TARGETS:
        if app in patch:
            val = str(patch[app] or "follow").strip().lower()
            if val == "follow" or val in VALID_JUNO_THEMES:
                current[app] = val
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Juno OS Per-App Theme Overrides (Phase 6)",
        "schema_version = 1",
        "",
        "[app_themes]",
    ]
    for app in APP_THEME_TARGETS:
        lines.append(f"{app} = {_toml_val(current[app])}")
    tmp = target.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return current


def load_clock_widget_config(path: Path | None = None) -> dict[str, Any]:
    target = _expand(path or DEFAULT_CLOCK_WIDGET_PATH)
    cfg = dict(DEFAULT_CLOCK_WIDGET)
    if not target.is_file():
        return cfg
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return cfg
    sec = data.get("clock_widget", {}) if isinstance(data, dict) else {}
    if not isinstance(sec, dict):
        return cfg
    surface = str(sec.get("surface", cfg["surface"])).strip().lower()
    if surface in CLOCK_SURFACES:
        cfg["surface"] = surface
    orient = str(sec.get("orientation", cfg["orientation"])).strip().lower()
    if orient in CLOCK_ORIENTATIONS:
        cfg["orientation"] = orient
    if "borderEnabled" in sec:
        cfg["borderEnabled"] = bool(sec["borderEnabled"])
    if "borderWidthPx" in sec:
        try:
            cfg["borderWidthPx"] = round(max(0.5, min(3.0, float(sec["borderWidthPx"]))), 1)
        except (TypeError, ValueError):
            pass
    if "borderOpacity" in sec:
        try:
            cfg["borderOpacity"] = max(0, min(100, int(sec["borderOpacity"])))
        except (TypeError, ValueError):
            pass
    if "borderRadiusPx" in sec:
        try:
            cfg["borderRadiusPx"] = max(0, min(36, int(sec["borderRadiusPx"])))
        except (TypeError, ValueError):
            pass
    if "fontFamily" in sec and str(sec["fontFamily"]).strip():
        cfg["fontFamily"] = str(sec["fontFamily"]).strip()[:48]
    if "scale" in sec:
        try:
            cfg["scale"] = max(60, min(170, int(sec["scale"])))
        except (TypeError, ValueError):
            pass
    if "xPct" in sec:
        try:
            cfg["xPct"] = round(max(4.0, min(96.0, float(sec["xPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "yPct" in sec:
        try:
            cfg["yPct"] = round(max(4.0, min(92.0, float(sec["yPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "locked" in sec:
        cfg["locked"] = bool(sec["locked"])
    if "showDate" in sec:
        cfg["showDate"] = bool(sec["showDate"])
    if "showSeconds" in sec:
        cfg["showSeconds"] = bool(sec["showSeconds"])
    return cfg


def save_clock_widget_config(
    patch: Mapping[str, Any],
    path: Path | None = None,
) -> dict[str, Any]:
    target = _expand(path or DEFAULT_CLOCK_WIDGET_PATH)
    cfg = load_clock_widget_config(target)
    if "surface" in patch and str(patch["surface"]).strip().lower() in CLOCK_SURFACES:
        cfg["surface"] = str(patch["surface"]).strip().lower()
    if "orientation" in patch and str(patch["orientation"]).strip().lower() in CLOCK_ORIENTATIONS:
        cfg["orientation"] = str(patch["orientation"]).strip().lower()
    if "borderEnabled" in patch:
        cfg["borderEnabled"] = bool(patch["borderEnabled"])
    if "borderWidthPx" in patch:
        try:
            cfg["borderWidthPx"] = round(max(0.5, min(3.0, float(patch["borderWidthPx"]))), 1)
        except (TypeError, ValueError):
            pass
    if "borderOpacity" in patch:
        try:
            cfg["borderOpacity"] = max(0, min(100, int(patch["borderOpacity"])))
        except (TypeError, ValueError):
            pass
    if "borderRadiusPx" in patch:
        try:
            cfg["borderRadiusPx"] = max(0, min(36, int(patch["borderRadiusPx"])))
        except (TypeError, ValueError):
            pass
    if "fontFamily" in patch and str(patch["fontFamily"]).strip():
        cfg["fontFamily"] = str(patch["fontFamily"]).strip()[:48]
    if "scale" in patch:
        try:
            cfg["scale"] = max(60, min(170, int(patch["scale"])))
        except (TypeError, ValueError):
            pass
    if "xPct" in patch:
        try:
            cfg["xPct"] = round(max(4.0, min(96.0, float(patch["xPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "yPct" in patch:
        try:
            cfg["yPct"] = round(max(4.0, min(92.0, float(patch["yPct"]))), 2)
        except (TypeError, ValueError):
            pass
    if "locked" in patch:
        cfg["locked"] = bool(patch["locked"])
    if "showDate" in patch:
        cfg["showDate"] = bool(patch["showDate"])
    if "showSeconds" in patch:
        cfg["showSeconds"] = bool(patch["showSeconds"])

    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Juno OS Desktop Clock Widget Studio Configuration (Phase 6)",
        "schema_version = 1",
        "",
        "[clock_widget]",
    ]
    for k, v in cfg.items():
        lines.append(f"{k} = {_toml_val(v)}")
    tmp = target.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return cfg


# =========================================================================
# FastAPI Route Registration (prepended ahead of vendor/juno_v2 SPA catch-all)
# =========================================================================


def _prepend_api_route(app: Any, path: str, endpoint: Any, methods: list[str]) -> None:
    app.add_api_route(path, endpoint, methods=methods)
    routes = getattr(getattr(app, "router", None), "routes", None)
    if isinstance(routes, list) and len(routes) > 1:
        route = routes.pop()
        routes.insert(0, route)


def register_phase6_bridge_routes(
    app: Any,
    *,
    share_manager: EphemeralLanShareManager | None = None,
    app_themes_path: Path | None = None,
    clock_widget_path: Path | None = None,
) -> EphemeralLanShareManager:
    """Register all Phase 6.2 hardware, network, power, share, and config endpoints."""
    mgr = share_manager or EphemeralLanShareManager()

    def api_gpu() -> dict[str, Any]:
        return read_gpu_telemetry()

    def api_wifi_status() -> dict[str, Any]:
        props = wifi_properties()
        scan = wifi_scan(rescan=False)
        return {
            "ok": True,
            "enabled": scan.get("enabled", False),
            "active": props if props.get("ssid") else None,
            "networks": scan.get("networks", []),
        }

    def api_wifi_scan(rescan: int = 0) -> dict[str, Any]:
        return wifi_scan(rescan=bool(rescan))

    def api_wifi_radio(payload: dict[str, Any]) -> dict[str, Any]:
        return wifi_set_radio(bool(payload.get("enabled", True)))

    def api_wifi_connect(payload: dict[str, Any]) -> dict[str, Any]:
        return wifi_connect(
            str(payload.get("ssid", "")),
            password=str(payload.get("password", "")),
            autoconnect=bool(payload.get("autoconnect", True)),
        )

    def api_wifi_disconnect(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        dev = str((payload or {}).get("device", ""))
        return wifi_disconnect(dev)

    def api_wifi_forget(payload: dict[str, Any]) -> dict[str, Any]:
        return wifi_forget(str(payload.get("ssid", "")))

    def api_wifi_properties(ssid: str = "") -> dict[str, Any]:
        return wifi_properties(ssid)

    def api_wifi_share() -> dict[str, Any]:
        return wifi_share_credentials()

    def api_bt_status() -> dict[str, Any]:
        return bluetooth_status()

    def api_bt_power(payload: dict[str, Any]) -> dict[str, Any]:
        return bluetooth_set_power(bool(payload.get("enabled", True)))

    def api_bt_scan(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        secs = int((payload or {}).get("seconds", 5) or 5)
        return bluetooth_scan(seconds=secs)

    def api_bt_device(payload: dict[str, Any]) -> dict[str, Any]:
        return bluetooth_device_action(
            str(payload.get("mac", "")),
            str(payload.get("action", "")),
        )

    def api_bt_audio_profile(payload: dict[str, Any]) -> dict[str, Any]:
        return bluetooth_set_audio_profile(
            str(payload.get("mac", "")),
            str(payload.get("profile", "")),
        )

    def api_devices() -> dict[str, Any]:
        return list_connected_devices()

    def api_devices_eject(payload: dict[str, Any]) -> dict[str, Any]:
        return safe_eject_usb_drive(str(payload.get("device", "")))

    def api_power() -> dict[str, Any]:
        return read_power_telemetry()

    def api_power_profile(payload: dict[str, Any]) -> dict[str, Any]:
        return set_power_profile(str(payload.get("profile", "balanced")))

    def api_share_status() -> dict[str, Any]:
        return mgr.status()

    def api_share_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        files = (payload or {}).get("files")
        return mgr.start(files if isinstance(files, list) else [])

    def api_share_stop() -> dict[str, Any]:
        return mgr.stop()

    def api_share_bluetooth(payload: dict[str, Any]) -> dict[str, Any]:
        return send_file_via_bluetooth(str(payload.get("path", "")))

    def api_get_app_themes() -> dict[str, Any]:
        return {"ok": True, "appThemes": load_app_theme_overrides(app_themes_path)}

    def api_put_app_themes(payload: dict[str, Any]) -> dict[str, Any]:
        saved = save_app_theme_overrides(payload or {}, app_themes_path)
        return {"ok": True, "appThemes": saved}

    def api_get_clock_widget() -> dict[str, Any]:
        return {"ok": True, "clockWidget": load_clock_widget_config(clock_widget_path)}

    def api_put_clock_widget(payload: dict[str, Any]) -> dict[str, Any]:
        saved = save_clock_widget_config(payload or {}, clock_widget_path)
        return {"ok": True, "clockWidget": saved}

    route_specs: list[tuple[str, Any, list[str]]] = [
        ("/api/bridge/gpu", api_gpu, ["GET"]),
        ("/api/bridge/wifi/status", api_wifi_status, ["GET"]),
        ("/api/bridge/wifi/scan", api_wifi_scan, ["GET"]),
        ("/api/bridge/wifi/radio", api_wifi_radio, ["POST"]),
        ("/api/bridge/wifi/connect", api_wifi_connect, ["POST"]),
        ("/api/bridge/wifi/disconnect", api_wifi_disconnect, ["POST"]),
        ("/api/bridge/wifi/forget", api_wifi_forget, ["POST"]),
        ("/api/bridge/wifi/properties", api_wifi_properties, ["GET"]),
        ("/api/bridge/wifi/share", api_wifi_share, ["GET"]),
        ("/api/bridge/bluetooth/status", api_bt_status, ["GET"]),
        ("/api/bridge/bluetooth/power", api_bt_power, ["POST"]),
        ("/api/bridge/bluetooth/scan", api_bt_scan, ["POST"]),
        ("/api/bridge/bluetooth/device", api_bt_device, ["POST"]),
        ("/api/bridge/bluetooth/audio-profile", api_bt_audio_profile, ["POST"]),
        ("/api/bridge/devices", api_devices, ["GET"]),
        ("/api/bridge/devices/eject", api_devices_eject, ["POST"]),
        ("/api/bridge/power", api_power, ["GET"]),
        ("/api/bridge/power/profile", api_power_profile, ["POST"]),
        ("/api/bridge/share/status", api_share_status, ["GET"]),
        ("/api/bridge/share/start", api_share_start, ["POST"]),
        ("/api/bridge/share/stop", api_share_stop, ["POST"]),
        ("/api/bridge/share/bluetooth", api_share_bluetooth, ["POST"]),
        ("/api/bridge/config/app-themes", api_get_app_themes, ["GET"]),
        ("/api/bridge/config/app-themes", api_put_app_themes, ["PUT", "POST"]),
        ("/api/bridge/config/clock-widget", api_get_clock_widget, ["GET"]),
        ("/api/bridge/config/clock-widget", api_put_clock_widget, ["PUT", "POST"]),
    ]
    for path, endpoint, methods in reversed(route_specs):
        _prepend_api_route(app, path, endpoint, methods)

    return mgr
