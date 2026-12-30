"""Juno OS 1.0 Phase 4 — Persistent Alarm Store & Drift-Free Timer Math (`alarms.py`).

Persists user alarms atomically to `~/.config/juno/alarms.json` (LF-only, zero credentials),
evaluates due scheduled/snoozed alarms cleanly without double-firing, and provides pure
wall-clock timer math helpers.
"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import time
from typing import Any
import uuid

DEFAULT_ALARMS_JSON = "~/.config/juno/alarms.json"
VALID_DAYS: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def alarms_path(custom_path: Path | None = None) -> Path:
    return custom_path or Path(os.path.expanduser(DEFAULT_ALARMS_JSON))


def normalize_time_str(raw: str) -> str:
    """Normalize an alarm time string into strict 24-hour `HH:MM` format."""
    text = (raw or "").strip()
    parts = text.split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid alarm time: {raw!r}")
    hh = int(parts[0])
    mm = int(parts[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Alarm time out of range: {raw!r}")
    return f"{hh:02d}:{mm:02d}"


def normalize_days(days: list[str] | tuple[str, ...] | None) -> list[str]:
    if not days:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for d in days:
        clean = str(d).strip().title()[:3]
        if clean in VALID_DAYS and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def load_alarms(path: Path | None = None) -> list[dict[str, Any]]:
    target = alarms_path(path)
    if not target.is_file():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []

    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            t_str = normalize_time_str(str(item.get("time", "")))
        except ValueError:
            continue
        snooze = item.get("snoozeUntil")
        out.append(
            {
                "id": str(item.get("id") or uuid.uuid4().hex[:10]),
                "time": t_str,
                "label": str(item.get("label", "")).strip()[:64] or "Alarm",
                "days": normalize_days(item.get("days")),
                "enabled": bool(item.get("enabled", True)),
                "snoozeUntil": int(snooze) if isinstance(snooze, (int, float)) and snooze > 0 else None,
            }
        )
    out.sort(key=lambda a: (a["time"], a["label"].lower()))
    return out


def save_alarms(alarms: list[dict[str, Any]], path: Path | None = None) -> bool:
    target = alarms_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    cleaned: list[dict[str, Any]] = []
    for item in alarms:
        if not isinstance(item, dict):
            continue
        try:
            t_str = normalize_time_str(str(item.get("time", "")))
        except ValueError:
            continue
        snooze = item.get("snoozeUntil")
        cleaned.append(
            {
                "id": str(item.get("id") or uuid.uuid4().hex[:10]),
                "time": t_str,
                "label": str(item.get("label", "")).strip()[:64] or "Alarm",
                "days": normalize_days(item.get("days")),
                "enabled": bool(item.get("enabled", True)),
                "snoozeUntil": int(snooze) if isinstance(snooze, (int, float)) and snooze > 0 else None,
            }
        )
    cleaned.sort(key=lambda a: (a["time"], a["label"].lower()))
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cleaned, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return True


def create_alarm(
    alarms: list[dict[str, Any]],
    time_str: str,
    label: str = "Alarm",
    days: list[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    norm_time = normalize_time_str(time_str)
    entry = {
        "id": uuid.uuid4().hex[:10],
        "time": norm_time,
        "label": (label or "").strip()[:64] or "Alarm",
        "days": normalize_days(days),
        "enabled": True,
        "snoozeUntil": None,
    }
    updated = [*alarms, entry]
    updated.sort(key=lambda a: (a["time"], a["label"].lower()))
    return updated, entry


def toggle_alarm(alarms: list[dict[str, Any]], alarm_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for a in alarms:
        copy = dict(a)
        if copy.get("id") == alarm_id:
            copy["enabled"] = not bool(copy.get("enabled", True))
            if not copy["enabled"]:
                copy["snoozeUntil"] = None
        out.append(copy)
    return out


def delete_alarm(alarms: list[dict[str, Any]], alarm_id: str) -> list[dict[str, Any]]:
    return [dict(a) for a in alarms if a.get("id") != alarm_id]


def snooze_alarm(
    alarms: list[dict[str, Any]],
    alarm_id: str,
    minutes: int = 5,
    now_ts: float | None = None,
) -> list[dict[str, Any]]:
    base = time.time() if now_ts is None else float(now_ts)
    until = int(base + max(1, int(minutes)) * 60)
    out: list[dict[str, Any]] = []
    for a in alarms:
        copy = dict(a)
        if copy.get("id") == alarm_id:
            copy["enabled"] = True
            copy["snoozeUntil"] = until
        out.append(copy)
    return out


def dismiss_alarm(alarms: list[dict[str, Any]], alarm_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for a in alarms:
        copy = dict(a)
        if copy.get("id") == alarm_id:
            copy["snoozeUntil"] = None
            if not copy.get("days"):
                copy["enabled"] = False
        out.append(copy)
    return out


def check_due_alarms(
    alarms: list[dict[str, Any]],
    now_dt: datetime | None = None,
    fired_keys: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (due_alarms, updated_alarms) for current wall-clock minute or expired snooze."""
    now = now_dt or datetime.now()
    now_ts = int(now.timestamp())
    hhmm = now.strftime("%H:%M")
    day_abbr = VALID_DAYS[now.weekday()]
    minute_stamp = now.strftime("%Y-%m-%d %H:%M")
    fired = fired_keys if fired_keys is not None else set()

    due: list[dict[str, Any]] = []
    updated: list[dict[str, Any]] = []

    for a in alarms:
        copy = dict(a)
        aid = str(copy.get("id", ""))
        if not copy.get("enabled", False):
            updated.append(copy)
            continue

        snooze_until = copy.get("snoozeUntil")
        if isinstance(snooze_until, (int, float)) and snooze_until > 0 and now_ts >= int(snooze_until):
            key = f"snooze:{aid}:{int(snooze_until)}"
            copy["snoozeUntil"] = None
            if key not in fired:
                fired.add(key)
                due.append(copy)
            updated.append(copy)
            continue

        days = copy.get("days") or []
        day_ok = (not days) or (day_abbr in days)
        if copy.get("time") == hhmm and day_ok:
            key = f"sched:{aid}:{minute_stamp}"
            if key not in fired:
                fired.add(key)
                due.append(copy)
        updated.append(copy)

    return due, updated


def compute_timer_remaining_ms(end_ms: int, now_ms: int) -> int:
    """Drift-free wall-clock countdown math returning remaining milliseconds (>= 0)."""
    return max(0, int(end_ms) - int(now_ms))


def format_timer_hms(remaining_ms: int) -> str:
    """Format remaining milliseconds cleanly as `HH:MM:SS` or `MM:SS`."""
    total_sec = max(0, (int(remaining_ms) + 999) // 1000)
    hours, rem = divmod(total_sec, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"
