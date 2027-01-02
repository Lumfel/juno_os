"""Juno OS 1.0 Phase 4 — Live `niri` Wayland Window Tabbing Helper (`niri_windows.py`).

Queries `niri msg -j windows` cleanly with low overhead (auto-resolving `/usr/local/bin/niri`
and `$XDG_RUNTIME_DIR/niri.*.sock` when needed), normalizes every open Wayland toplevel
window for the Juno Taskbar Tab Strip, and dispatches `focus-window` / `close-window`.
"""

from __future__ import annotations

from collections.abc import Collection, MutableMapping
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

MINIMIZED_WORKSPACE_NAME = "juno-minimized"

INTERNAL_SHELL_APP_IDS: frozenset[str] = frozenset(
    {
        "org.junoos.shell.ui",
        "org.junoos.lock.ui",
        "juno-shell",
        "juno-shell-ui",
        "juno-lock",
        "juno-lock-ui",
    }
)


def resolve_niri_binary() -> str | None:
    """Locate the `niri` executable even when `/usr/local/bin` is omitted from PATH."""
    found = shutil.which("niri")
    if found:
        return found
    for cand in ("/usr/local/bin/niri", "/usr/bin/niri"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def resolve_niri_env() -> dict[str, str]:
    """Return environment with `NIRI_SOCKET` populated (auto-discovered if unset)."""
    env = os.environ.copy()
    if env.get("NIRI_SOCKET") and os.path.exists(env["NIRI_SOCKET"]):
        return env
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid() if hasattr(os, 'getuid') else 1000}"
    rpath = Path(runtime_dir)
    if rpath.is_dir():
        socks = sorted(
            rpath.glob("niri.*.sock"),
            key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
            reverse=True,
        )
        if socks:
            env["NIRI_SOCKET"] = str(socks[0])
    return env


def infer_window_icon(app_id: str, title: str) -> str:
    """Map a Wayland app_id/title to our 1.25px monochrome offline icon pack."""
    aid = (app_id or "").strip().lower()
    ttl = (title or "").strip().lower()

    if "terminal" in aid or aid in ("foot", "alacritty", "kitty", "xterm") or ttl == "terminal":
        return "terminal"
    if "monitor" in aid or "task manager" in ttl or "htop" in ttl:
        return "activity"
    if "zen" in aid or "firefox" in aid or "browser" in aid:
        return "globe"
    if "devifer" in aid or "code" in aid or "zed" in aid:
        return "code"
    if any(k in aid for k in ("thunar", "nautilus", "pcmanfm", "dolphin", "files")):
        return "folder"
    if "juno" in aid or "juno" in ttl:
        if "chat" in ttl:
            return "message-circle"
        if "storyboard" in ttl:
            return "book-open"
        if "word" in ttl:
            return "file-text"
        if "slides" in ttl:
            return "presentation"
        if "gallery" in ttl:
            return "images"
        if "piano" in ttl or "music" in ttl:
            return "music"
        if "tasks" in ttl or "workspace" in ttl or "gantt" in ttl:
            return "layers"
        if "settings" in ttl:
            return "settings"
    return "layout-grid"


def shorten_window_title(app_id: str, title: str, max_len: int = 16) -> str:
    raw = (title or "").strip() or (app_id or "").strip() or "Window"
    for suffix in (" — Zen Browser", " - Zen Browser", " — Juno OS", " - Juno OS"):
        if raw.endswith(suffix) and len(raw) > len(suffix):
            raw = raw[: -len(suffix)].strip()
    if len(raw) <= max_len:
        return raw
    return raw[: max(1, max_len - 1)].rstrip() + "…"


def parse_niri_workspaces_json(raw_json: str) -> list[dict[str, Any]]:
    """Parse `niri msg -j workspaces` JSON array into normalized workspace dicts."""
    if not raw_json or not raw_json.strip():
        return []
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []

    out: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        ws_id = item.get("id")
        if isinstance(ws_id, bool) or not isinstance(ws_id, int):
            continue
        idx = item.get("idx")
        name = item.get("name")
        out.append(
            {
                "id": ws_id,
                "idx": idx if isinstance(idx, int) and not isinstance(idx, bool) else 1,
                "name": str(name).strip() if isinstance(name, str) and name.strip() else None,
                "output": str(item.get("output") or "").strip() or None,
                "is_active": bool(item.get("is_active", False)),
                "is_focused": bool(item.get("is_focused", False)),
            }
        )
    out.sort(key=lambda w: (w["output"] or "", w["idx"], w["id"]))
    return out


def parse_niri_windows_json(
    raw_json: str,
    *,
    minimized_workspace_ids: Collection[int] = (),
    tracked_minimized_ids: Collection[int] = (),
) -> list[dict[str, Any]]:
    """Parse `niri msg -j windows` JSON array into normalized taskbar tab dicts."""
    if not raw_json or not raw_json.strip():
        return []
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []

    min_ws_set = set(minimized_workspace_ids)
    min_id_set = set(tracked_minimized_ids)
    out: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int):
            continue
        app_id = str(item.get("app_id") or "").strip()
        if app_id.lower() in INTERNAL_SHELL_APP_IDS:
            continue
        title = str(item.get("title") or app_id or f"Window {raw_id}").strip()
        ws_id = item.get("workspace_id")
        ws_int = ws_id if isinstance(ws_id, int) and not isinstance(ws_id, bool) else None
        raw_pid = item.get("pid")
        pid_int = raw_pid if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) else None
        is_floating = bool(item.get("is_floating", False))

        win_size: tuple[int, int] | None = None
        layout = item.get("layout")
        if isinstance(layout, dict):
            wsz = layout.get("window_size")
            if (
                isinstance(wsz, list)
                and len(wsz) == 2
                and all(isinstance(v, (int, float)) and v > 0 for v in wsz)
            ):
                win_size = (int(wsz[0]), int(wsz[1]))

        is_minimized = bool((ws_int is not None and ws_int in min_ws_set) or (raw_id in min_id_set))
        out.append(
            {
                "id": raw_id,
                "pid": pid_int,
                "appId": app_id,
                "title": title,
                "shortTitle": shorten_window_title(app_id, title),
                "icon": infer_window_icon(app_id, title),
                "focused": False if is_minimized else bool(item.get("is_focused", False)),
                "minimized": is_minimized,
                "isFloating": is_floating,
                "windowSize": list(win_size) if win_size else None,
                "workspaceId": ws_int,
            }
        )

    # Stable ordering by window id so tabs never jump around when clicking between them
    out.sort(key=lambda w: w["id"])
    return out


def query_niri_workspaces(timeout: float = 0.7) -> list[dict[str, Any]]:
    """Run `niri msg -j workspaces` safely (returns [] if not inside niri)."""
    niri_bin = resolve_niri_binary()
    if niri_bin is None:
        return []
    try:
        res = subprocess.run(
            [niri_bin, "msg", "-j", "workspaces"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
            env=resolve_niri_env(),
            check=False,
        )
        if res.returncode != 0:
            return []
        return parse_niri_workspaces_json(res.stdout or "")
    except Exception:
        return []


def query_niri_windows(
    timeout: float = 0.7,
    *,
    tracked_minimized: MutableMapping[int, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run `niri msg -j windows` (and `workspaces`) safely, tagging minimized windows."""
    niri_bin = resolve_niri_binary()
    if niri_bin is None:
        return []
    env = resolve_niri_env()
    workspaces = query_niri_workspaces(timeout=timeout)
    min_ws_ids = {
        w["id"]
        for w in workspaces
        if (w.get("name") or "").lower() == MINIMIZED_WORKSPACE_NAME
    }
    active_ws_ids = {
        w["id"]
        for w in workspaces
        if (w.get("is_focused") or w.get("is_active"))
        and (w.get("name") or "").lower() != MINIMIZED_WORKSPACE_NAME
    }
    try:
        res = subprocess.run(
            [niri_bin, "msg", "-j", "windows"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
        if res.returncode != 0:
            return []
        # If a dynamically minimized window was brought back to an active workspace externally
        # (e.g. via keyboard shortcut), clear its stale tracked_minimized entry automatically.
        if tracked_minimized:
            raw_list = parse_niri_windows_json(res.stdout or "")
            live_ids = {w["id"] for w in raw_list}
            for stale_id in [wid for wid in list(tracked_minimized.keys()) if wid not in live_ids]:
                tracked_minimized.pop(stale_id, None)
            for w in raw_list:
                wid = w["id"]
                ws_id = w.get("workspaceId")
                if (
                    wid in tracked_minimized
                    and ws_id is not None
                    and ws_id in active_ws_ids
                    and ws_id not in min_ws_ids
                ):
                    tracked_minimized.pop(wid, None)

        tracked_ids = tuple(tracked_minimized.keys()) if tracked_minimized else ()
        return parse_niri_windows_json(
            res.stdout or "",
            minimized_workspace_ids=min_ws_ids,
            tracked_minimized_ids=tracked_ids,
        )
    except Exception:
        return []


def resolve_target_window(
    windows: list[dict[str, Any]],
    target: int | str | None,
) -> dict[str, Any] | None:
    """Resolve an IPC target (`12`, `'12'`, `'pid:4321'`, or `'focused'`) to a window dict."""
    if isinstance(target, int) and not isinstance(target, bool):
        return next((w for w in windows if w["id"] == target), None)
    raw = str(target or "focused").strip()
    if not raw or raw == "focused":
        return next((w for w in windows if w.get("focused") and not w.get("minimized")), None)
    if raw.isdigit():
        wid = int(raw)
        return next((w for w in windows if w["id"] == wid), None)
    if raw.startswith("pid:"):
        pid_str = raw[4:].strip()
        if pid_str.isdigit():
            pid_val = int(pid_str)
            matches = [w for w in windows if w.get("pid") == pid_val]
            if not matches:
                return None
            return next((w for w in matches if w.get("focused")), matches[-1])
    return None


def _run_niri_action(args: list[str], timeout: float = 0.8) -> bool:
    niri_bin = resolve_niri_binary()
    if niri_bin is None:
        return False
    try:
        res = subprocess.run(
            [niri_bin, "msg", "action", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env=resolve_niri_env(),
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def _active_normal_workspace_ref(workspaces: list[dict[str, Any]]) -> str:
    """Return workspace name or 1-based index of the currently active non-minimized workspace."""
    normal = [
        w for w in workspaces if (w.get("name") or "").lower() != MINIMIZED_WORKSPACE_NAME
    ]
    focused = next((w for w in normal if w.get("is_focused")), None)
    active = focused or next((w for w in normal if w.get("is_active")), None) or (normal[0] if normal else None)
    if active is None:
        return "1"
    if active.get("name"):
        return str(active["name"])
    return str(int(active.get("idx") or 1))


def minimize_niri_window(
    target: int | str | None,
    tracked_minimized: MutableMapping[int, Any] | None = None,
) -> bool:
    """Minimize any Wayland/Xwayland window in `niri` by parking it on `juno-minimized` (`--focus false`)."""
    workspaces = query_niri_workspaces()
    windows = query_niri_windows(tracked_minimized=tracked_minimized)
    win = resolve_target_window(windows, target)
    if win is None:
        return False
    win_id = int(win["id"])
    origin_ref = _active_normal_workspace_ref(workspaces)
    ws_by_id = {w["id"]: w for w in workspaces}
    if win.get("workspaceId") in ws_by_id:
        src_ws = ws_by_id[win["workspaceId"]]
        if (src_ws.get("name") or "").lower() != MINIMIZED_WORKSPACE_NAME:
            origin_ref = str(src_ws["name"]) if src_ws.get("name") else str(int(src_ws.get("idx") or 1))

    moved = _run_niri_action(
        [
            "move-window-to-workspace",
            "--window-id",
            str(win_id),
            "--focus",
            "false",
            MINIMIZED_WORKSPACE_NAME,
        ]
    )
    if not moved:
        # Fallback if `workspace "juno-minimized"` was not yet reloaded in the active niri session:
        # park on the trailing empty dynamic workspace index without switching focus.
        max_idx = max((int(w.get("idx") or 1) for w in workspaces), default=1)
        moved = _run_niri_action(
            [
                "move-window-to-workspace",
                "--window-id",
                str(win_id),
                "--focus",
                "false",
                str(max(2, max_idx)),
            ]
        )
    if moved and tracked_minimized is not None:
        tracked_minimized[win_id] = {"origin": origin_ref}
    return moved


def restore_niri_window(
    target: int | str | None,
    tracked_minimized: MutableMapping[int, Any] | None = None,
) -> bool:
    """Restore a minimized window back onto the user's currently active workspace and focus it."""
    workspaces = query_niri_workspaces()
    windows = query_niri_windows(tracked_minimized=tracked_minimized)
    win = resolve_target_window(windows, target)
    if win is None:
        return False
    win_id = int(win["id"])
    dest_ref = _active_normal_workspace_ref(workspaces)
    moved = _run_niri_action(
        [
            "move-window-to-workspace",
            "--window-id",
            str(win_id),
            "--focus",
            "false",
            dest_ref,
        ]
    )
    if not moved:
        return False
    if tracked_minimized is not None:
        tracked_minimized.pop(win_id, None)
    return focus_niri_window(win_id)


def toggle_maximize_niri_window(
    target: int | str | None,
    tracked_maximized: MutableMapping[int, tuple[int, int]] | None = None,
) -> bool:
    """Toggle maximize/restore reliably across `niri` v25.02 (`open-floating true`) and v25.05+."""
    windows = query_niri_windows()
    win = resolve_target_window(windows, target)
    if win is None:
        return False
    win_id = int(win["id"])

    # 1. Try native `maximize-window-to-edges` first (supported in niri v25.05+)
    if _run_niri_action(["maximize-window-to-edges", "--id", str(win_id)]):
        return True

    # 2. Fallback for niri v25.02 with `open-floating true`:
    #    - Maximize: save floating [width, height], move to tiling column, and maximize-column
    #      (fills 100% of the working area cleanly above the 72px exclusive_zone dock!).
    #    - Unmaximize: move back to floating, restore saved [width, height], and center.
    saved_map = tracked_maximized if tracked_maximized is not None else {}
    is_floating = bool(win.get("isFloating", True))
    if win_id in saved_map or not is_floating:
        saved_sz = saved_map.pop(win_id, None)
        ok = _run_niri_action(["move-window-to-floating", "--id", str(win_id)])
        if saved_sz is not None:
            w_px, h_px = saved_sz
            _run_niri_action(["set-window-width", "--id", str(win_id), str(int(w_px))])
            _run_niri_action(["set-window-height", "--id", str(win_id), str(int(h_px))])
        _run_niri_action(["center-window", "--id", str(win_id)])
        focus_niri_window(win_id)
        return ok

    wsz = win.get("windowSize")
    if isinstance(wsz, list) and len(wsz) == 2:
        saved_map[win_id] = (int(wsz[0]), int(wsz[1]))
    else:
        saved_map[win_id] = (960, 640)
    ok_tile = _run_niri_action(["move-window-to-tiling", "--id", str(win_id)])
    focus_niri_window(win_id)
    ok_col = _run_niri_action(["maximize-column"])
    return ok_tile or ok_col


def focus_niri_window(win_id: int) -> bool:
    niri_bin = resolve_niri_binary()
    if niri_bin is None:
        return False
    try:
        res = subprocess.run(
            [niri_bin, "msg", "action", "focus-window", "--id", str(int(win_id))],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=0.8,
            env=resolve_niri_env(),
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def focus_or_raise_niri_window(
    win_id: int,
    tracked_minimized: MutableMapping[int, Any] | None = None,
) -> bool:
    """Focus and raise any open or minimized window to the front via `niri msg action focus-window --id`."""
    wid = int(win_id)
    if tracked_minimized is not None and wid in tracked_minimized:
        return restore_niri_window(wid, tracked_minimized)
    # Check if the window is parked on the `juno-minimized` workspace even if not in tracked_minimized
    windows = query_niri_windows(tracked_minimized=tracked_minimized)
    match = next((w for w in windows if w["id"] == wid), None)
    if match is not None and match.get("minimized"):
        return restore_niri_window(wid, tracked_minimized)
    return focus_niri_window(wid)


def find_window_by_app_id(
    app_ids: Collection[str],
    *,
    windows: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Return the first open niri window matching one of `app_ids` (case-insensitive)."""
    wanted = {a.strip().lower() for a in app_ids if a and a.strip()}
    if not wanted:
        return None
    live = query_niri_windows() if windows is None else windows
    for w in live:
        aid = str(w.get("appId") or "").strip().lower()
        if aid in wanted:
            return w
    return None


def close_niri_window(win_id: int) -> bool:
    niri_bin = resolve_niri_binary()
    if niri_bin is None:
        return False
    try:
        res = subprocess.run(
            [niri_bin, "msg", "action", "close-window", "--id", str(int(win_id))],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=0.8,
            env=resolve_niri_env(),
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False
