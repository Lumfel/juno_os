#!/usr/bin/env python3
"""Juno OS 1.0 Phase 6.5 — Frosted Liquid Glass File Manager (`juno-files`).

Preserves the clean 2-pane File Manager layout (left sidebar Places & Removable USB
drives + right integrated header bar & main file grid/list), styled with Frosted Liquid
Glass material, unified theme-adaptive inline SVG glass icon tiles, per-app theme
override support (`files` in `~/.config/juno/app-themes.toml`), everyday file actions,
and an integrated Local File Sharing drawer (LAN QR browser drop + Bluetooth send).
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import urllib.error
import urllib.request
from typing import Any

UI_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = UI_ROOT.parent
WEB_DIR = UI_ROOT / "web"
BRIDGE_ROOT = REPO_ROOT / "juno-bridge"
for p in (str(UI_ROOT), str(BRIDGE_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from host.config import (  # noqa: E402
    expand_path,
    load_shell_state,
    resolve_app_theme,
)
from host.floating_window import (  # noqa: E402
    check_floating_gi_deps,
    configure_app_renderer_env,
    copy_clipboard_text,
    run_floating_webkit_app,
)
from host.system_bridge import _spawn_detached, open_user_path  # noqa: E402

try:
    from daemon.hardware_api import (  # noqa: E402
        EphemeralLanShareManager,
        list_removable_usb_drives,
        safe_eject_usb_drive,
        send_file_via_bluetooth,
    )
except Exception:  # pragma: no cover
    EphemeralLanShareManager = None  # type: ignore[assignment]
    list_removable_usb_drives = None  # type: ignore[assignment]
    safe_eject_usb_drive = None  # type: ignore[assignment]
    send_file_via_bluetooth = None  # type: ignore[assignment]


def _format_size(num: int) -> str:
    if num < 1024:
        return f"{num} B"
    for unit in ("KB", "MB", "GB", "TB"):
        num_f = num / 1024.0
        if num_f < 1024.0 or unit == "TB":
            return f"{num_f:.1f} {unit}" if num_f < 10 else f"{int(round(num_f))} {unit}"
        num = int(num_f)
    return f"{num} B"


def list_directory_entries(
    raw_dir: str | Path,
    *,
    show_hidden: bool = False,
) -> dict[str, Any]:
    target = expand_path(raw_dir)
    if not target.is_dir():
        target = Path.home()
    resolved = target.resolve()
    entries: list[dict[str, Any]] = []
    try:
        for item in sorted(
            resolved.iterdir(),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        ):
            name = item.name
            if not show_hidden and name.startswith("."):
                continue
            try:
                st = item.stat()
                is_dir = item.is_dir()
                size_bytes = 0 if is_dir else int(st.st_size)
                mtime = datetime.fromtimestamp(st.st_mtime).strftime("%b %d, %H:%M")
            except OSError:
                is_dir = item.is_dir()
                size_bytes = 0
                mtime = ""
            entries.append(
                {
                    "name": name,
                    "path": str(item),
                    "isDir": is_dir,
                    "size": "" if is_dir else _format_size(size_bytes),
                    "sizeBytes": size_bytes,
                    "modified": mtime,
                }
            )
    except OSError as exc:
        return {"ok": False, "path": str(resolved), "entries": [], "error": str(exc)}

    home = Path.home().resolve()
    crumbs: list[dict[str, str]] = []
    try:
        rel = resolved.relative_to(home)
        crumbs.append({"label": "Home", "path": str(home)})
        cur = home
        for part in rel.parts:
            cur = cur / part
            crumbs.append({"label": part, "path": str(cur)})
    except ValueError:
        crumbs.append({"label": str(resolved.anchor or "/"), "path": str(resolved.anchor or "/")})
        cur = Path(resolved.anchor or "/")
        for part in resolved.parts[1:]:
            cur = cur / part
            crumbs.append({"label": part, "path": str(cur)})

    parent = str(resolved.parent) if resolved.parent != resolved else str(resolved)
    return {
        "ok": True,
        "path": str(resolved),
        "parent": parent,
        "crumbs": crumbs,
        "entries": entries,
    }


def build_places_sidebar(home_dir: Path | None = None) -> list[dict[str, str]]:
    home = (home_dir or Path.home()).resolve()
    candidates = [
        ("Home", "home", home),
        ("Downloads", "downloads", home / "Downloads"),
        ("Documents", "documents", home / "Documents"),
        ("Pictures", "pictures", home / "Pictures"),
        ("Music", "music", home / "Music"),
        ("Videos", "video", home / "Videos"),
        ("Juno", "juno", home / "Juno"),
    ]
    out: list[dict[str, str]] = []
    for label, icon, path in candidates:
        if path == home or path.is_dir():
            out.append({"label": label, "icon": icon, "path": str(path)})
    return out


def safe_create_folder(parent_dir: str | Path, folder_name: str) -> tuple[bool, str]:
    clean = (folder_name or "").strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        return False, "Invalid folder name"
    base = expand_path(parent_dir).resolve()
    if not base.is_dir():
        return False, "Parent directory not found"
    target = (base / clean).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return False, "Blocked invalid path"
    if target.exists():
        return False, f"'{clean}' already exists"
    try:
        target.mkdir(parents=False, exist_ok=False)
        return True, f"Created {clean}"
    except OSError as exc:
        return False, str(exc)


def safe_rename_entry(raw_path: str | Path, new_name: str) -> tuple[bool, str]:
    clean = (new_name or "").strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        return False, "Invalid name"
    src = expand_path(raw_path).resolve()
    if not src.exists():
        return False, "Item not found"
    dst = (src.parent / clean).resolve()
    if dst.parent != src.parent:
        return False, "Blocked invalid rename"
    if dst.exists():
        return False, f"'{clean}' already exists"
    try:
        src.rename(dst)
        return True, f"Renamed to {clean}"
    except OSError as exc:
        return False, str(exc)


def move_to_trash(raw_path: str | Path, *, home_dir: Path | None = None) -> tuple[bool, str]:
    src = expand_path(raw_path).resolve()
    home = (home_dir or Path.home()).resolve()
    if not src.exists() or src == home or src == Path("/"):
        return False, "Cannot delete protected or missing path"
    trash_files = home / ".local" / "share" / "Trash" / "files"
    trash_files.mkdir(parents=True, exist_ok=True)
    dst = trash_files / src.name
    if dst.exists():
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        dst = trash_files / f"{src.stem}_{stamp}{src.suffix}"
    try:
        shutil.move(str(src), str(dst))
        return True, f"Moved {src.name} to Trash"
    except OSError as exc:
        return False, str(exc)


def _bridge_share_call(endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    url = f"http://127.0.0.1:8000{endpoint}"
    try:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method="POST" if payload is not None else "GET",
            headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:8000"},
        )
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Juno OS Phase 6.5 — Frosted Liquid Glass File Manager")
    parser.add_argument("path", nargs="?", default="", help="Initial directory to open")
    parser.add_argument("--check-deps", action="store_true", help="Verify GTK4 + WebKitGTK 6.0 GI deps")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved config and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    applied_env = configure_app_renderer_env()

    if args.check_deps:
        ok, msg = check_floating_gi_deps()
        print(msg)
        return 0 if ok else 1

    start_dir = expand_path(args.path) if args.path else Path.home()
    if not start_dir.is_dir():
        start_dir = Path.home()

    if args.dry_run:
        st = load_shell_state()
        print(
            json.dumps(
                {
                    "app": "juno-files",
                    "theme": resolve_app_theme("files", st.theme),
                    "system_theme": st.theme,
                    "hardware_profile": st.hardware_profile,
                    "renderer_env": applied_env,
                    "start_dir": str(start_dir.resolve()),
                    "html": str(WEB_DIR / "files.html"),
                    "html_exists": (WEB_DIR / "files.html").is_file(),
                },
                indent=2,
            )
        )
        return 0

    local_share = EphemeralLanShareManager() if EphemeralLanShareManager is not None else None
    nav_box: dict[str, Any] = {
        "cwd": str(start_dir.resolve()),
        "history": [str(start_dir.resolve())],
        "hist_idx": 0,
        "show_hidden": False,
        "share": {"active": False, "url": "", "sharedFiles": []},
    }

    def _usb_drives() -> list[dict[str, Any]]:
        if list_removable_usb_drives is None:
            return []
        try:
            return list_removable_usb_drives()
        except Exception:
            return []

    def push_state(ctx: dict[str, Any], toast: str = "") -> None:
        listing = list_directory_entries(nav_box["cwd"], show_hidden=nav_box["show_hidden"])
        nav_box["cwd"] = listing["path"]
        share_st = _bridge_share_call("/api/bridge/share/status")
        if share_st is None and local_share is not None:
            share_st = local_share.status()
        if isinstance(share_st, dict):
            nav_box["share"] = share_st
        payload = {
            "listing": listing,
            "places": build_places_sidebar(),
            "usbDrives": _usb_drives(),
            "canBack": nav_box["hist_idx"] > 0,
            "showHidden": nav_box["show_hidden"],
            "share": nav_box["share"],
            "toast": toast,
        }
        ctx["set_badge"](Path(listing["path"]).name or listing["path"])
        ctx["eval_js"](f"window.__junoFilesSync && window.__junoFilesSync({json.dumps(payload)});")

    def navigate_to(target_dir: str, ctx: dict[str, Any], *, push_history: bool = True) -> None:
        p = expand_path(target_dir)
        if not p.is_dir():
            push_state(ctx, toast="Folder not found")
            return
        resolved = str(p.resolve())
        if push_history and resolved != nav_box["cwd"]:
            nav_box["history"] = nav_box["history"][: nav_box["hist_idx"] + 1]
            nav_box["history"].append(resolved)
            nav_box["hist_idx"] = len(nav_box["history"]) - 1
        nav_box["cwd"] = resolved
        push_state(ctx)

    def on_js_message(data: dict[str, Any], ctx: dict[str, Any]) -> None:
        act = str(data.get("action", "")).strip()
        if act == "navigate":
            navigate_to(str(data.get("path", "")), ctx)
            return
        if act == "back":
            if nav_box["hist_idx"] > 0:
                nav_box["hist_idx"] -= 1
                nav_box["cwd"] = nav_box["history"][nav_box["hist_idx"]]
                push_state(ctx)
            return
        if act == "up":
            parent = str(Path(nav_box["cwd"]).parent)
            navigate_to(parent, ctx)
            return
        if act == "open":
            p = expand_path(str(data.get("path", "")))
            if p.is_dir():
                navigate_to(str(p), ctx)
            elif p.is_file():
                ok, msg = open_user_path(str(p))
                push_state(ctx, toast="" if ok else msg)
            return
        if act == "toggleHidden":
            nav_box["show_hidden"] = not nav_box["show_hidden"]
            push_state(ctx)
            return
        if act == "newFolder":
            ok, msg = safe_create_folder(nav_box["cwd"], str(data.get("name", "")))
            push_state(ctx, toast=msg)
            return
        if act == "rename":
            ok, msg = safe_rename_entry(str(data.get("path", "")), str(data.get("newName", "")))
            push_state(ctx, toast=msg)
            return
        if act == "trash":
            ok, msg = move_to_trash(str(data.get("path", "")))
            push_state(ctx, toast=msg)
            return
        if act == "copyPath":
            copy_clipboard_text(str(data.get("path", "")))
            push_state(ctx, toast="Path copied")
            return
        if act == "openTerminal":
            _spawn_detached(["juno-terminal", "--cwd", nav_box["cwd"]])
            return
        if act == "ejectUsb":
            dev = str(data.get("device", ""))
            res = _bridge_share_call("/api/bridge/devices/eject", {"device": dev})
            if res is None and safe_eject_usb_drive is not None:
                res = safe_eject_usb_drive(dev)
            msg = (res or {}).get("message") or (res or {}).get("error") or "Eject requested"
            push_state(ctx, toast=msg)
            return
        if act == "shareStart":
            files = data.get("files") if isinstance(data.get("files"), list) else []
            res = _bridge_share_call("/api/bridge/share/start", {"files": files})
            if res is None and local_share is not None:
                res = local_share.start(files)
            if isinstance(res, dict):
                nav_box["share"] = res
            push_state(ctx, toast="Local Share active")
            return
        if act == "shareStop":
            res = _bridge_share_call("/api/bridge/share/stop", {})
            if res is None and local_share is not None:
                res = local_share.stop()
            if isinstance(res, dict):
                nav_box["share"] = res
            push_state(ctx, toast="Local Share stopped")
            return
        if act == "shareBluetooth":
            fpath = str(data.get("path", ""))
            res = _bridge_share_call("/api/bridge/share/bluetooth", {"path": fpath})
            if res is None and send_file_via_bluetooth is not None:
                res = send_file_via_bluetooth(fpath)
            msg = (res or {}).get("message") or (res or {}).get("error") or "Bluetooth send unavailable"
            push_state(ctx, toast=msg)
            return
        if act == "refresh":
            push_state(ctx)
            return

    def on_shutdown(_ctx: dict[str, Any]) -> None:
        if local_share is not None:
            local_share.stop()

    return run_floating_webkit_app(
        app_id="org.junoos.files",
        title="Files",
        glyph="",
        html_file=WEB_DIR / "files.html",
        width=920,
        height=600,
        initial_badge=start_dir.name or "Home",
        app_theme_key="files",
        on_js_message=on_js_message,
        on_ready=push_state,
        on_shutdown=on_shutdown,
    )


if __name__ == "__main__":
    raise SystemExit(main())
