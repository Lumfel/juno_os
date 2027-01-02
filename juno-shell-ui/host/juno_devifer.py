#!/usr/bin/env python3
"""Juno OS 1.0 Phase 4 — Liquid Glass Devifer 3-Pane Code-Project Workbench (`juno-devifer`).

Frameless floating Wayland window (`Gtk.WindowHandle` + WebKitGTK 6.0 via `floating_window.py`),
live-synced across all 10 official Juno themes from `~/.config/juno/shell.toml`, backed by
`~/.local/share/juno/devifer/notes.toml` and `~/.config/juno/commands.toml`.
Works cleanly on VirtualBox VMSVGA, HP Victus RTX 4050, and 4 GB Intel Celeron.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import uuid
from typing import Any

UI_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = UI_ROOT / "web"
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import expand_path, load_shell_state  # noqa: E402
from host.devifer_backend import (  # noqa: E402
    inspect_apg_redacted,
    launch_project_in_editor,
    list_project_files,
    load_devifer_store,
    read_git_branch,
    read_git_remote,
    save_devifer_store,
    sync_default_editor_to_commands,
    trigger_os_notification,
)
from host.floating_window import (  # noqa: E402
    check_floating_gi_deps,
    configure_app_renderer_env,
    run_floating_webkit_app,
)
from host.niri_windows import (  # noqa: E402
    find_window_by_app_id,
    focus_or_raise_niri_window,
)
from host.system_bridge import _spawn_detached, launch_app, open_user_path  # noqa: E402

DEVIFER_APP_IDS: tuple[str, ...] = ("org.junoos.devifer", "devifer", "juno-devifer")


def _log_devifer(msg: str) -> None:
    try:
        rt = os.environ.get("XDG_RUNTIME_DIR", "").strip()
        log_path = (Path(rt) / "juno-devifer.log") if rt else Path("/tmp/juno-devifer.log")
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"[juno-devifer] {msg}\n")
    except OSError:
        pass


def try_focus_existing_devifer() -> bool:
    """If a Devifer window is already open in niri, raise and focus it instead of duplicating."""
    existing = find_window_by_app_id(DEVIFER_APP_IDS)
    if existing is None:
        return False
    return focus_or_raise_niri_window(int(existing["id"]))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 4 — Liquid Glass Devifer 3-Pane Code-Project Workbench"
    )
    parser.add_argument("--project", default="", help="Initial project id to focus")
    parser.add_argument("--new-window", action="store_true", help="Always open a new Devifer window")
    parser.add_argument("--check-deps", action="store_true", help="Verify GTK4 + WebKitGTK 6.0 GI deps")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved config, project summary, and exit")
    return parser.parse_args(argv)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    applied_env = configure_app_renderer_env()

    if args.check_deps:
        ok, msg = check_floating_gi_deps()
        print(msg)
        return 0 if ok else 1

    store = load_devifer_store()
    if args.dry_run:
        st = load_shell_state()
        print(
            json.dumps(
                {
                    "app": "juno-devifer",
                    "theme": st.theme,
                    "hardware_profile": st.hardware_profile,
                    "edition": st.edition,
                    "renderer_env": applied_env,
                    "html": str(WEB_DIR / "devifer.html"),
                    "html_exists": (WEB_DIR / "devifer.html").is_file(),
                    "project_count": len(store["projects"]),
                    "note_count": len(store["notes"]),
                    "default_editor": store["defaultEditor"],
                },
                indent=2,
            )
        )
        return 0

    if not args.new_window and not args.project and try_focus_existing_devifer():
        _log_devifer("Focused existing Devifer window in niri")
        return 0

    state_box: dict[str, Any] = {
        "store": store,
        "selected_id": "",
        "subpath": "",
    }
    if args.project and any(p["id"] == args.project for p in store["projects"]):
        state_box["selected_id"] = args.project
    elif store["projects"]:
        state_box["selected_id"] = store["projects"][0]["id"]

    def _find_project(pid: str) -> dict[str, Any] | None:
        return next((p for p in state_box["store"]["projects"] if p["id"] == pid), None)

    def push_state(ctx: dict[str, Any], toast: str = "") -> None:
        sel = _find_project(state_box["selected_id"])
        if sel is None and state_box["store"]["projects"]:
            sel = state_box["store"]["projects"][0]
            state_box["selected_id"] = sel["id"]
            state_box["subpath"] = ""

        files_info = (
            list_project_files(sel["path"], state_box["subpath"])
            if sel and sel.get("path")
            else {"ok": False, "subpath": "", "entries": []}
        )
        payload = {
            "store": state_box["store"],
            "selectedProjectId": state_box["selected_id"],
            "files": files_info,
            "apg": inspect_apg_redacted(state_box["store"].get("probeEnvVars") or ()),
            "toast": toast,
        }
        badge = f"{sel['name']} · {sel['branch']}" if sel and sel.get("branch") else (sel["name"] if sel else "Workspace")
        ctx["set_badge"](badge)
        ctx["eval_js"](
            f"window.__junoDeviferSync && window.__junoDeviferSync({json.dumps(payload)});"
        )

    def on_ready(ctx: dict[str, Any]) -> None:
        push_state(ctx)

    def on_js_message(data: dict[str, Any], ctx: dict[str, Any]) -> None:
        action = str(data.get("action", "")).strip()
        st = state_box["store"]

        if action == "selectProject":
            pid = str(data.get("id", "")).strip()
            if _find_project(pid) is not None:
                state_box["selected_id"] = pid
                state_box["subpath"] = ""
                push_state(ctx)
            return

        if action == "browsePath":
            state_box["subpath"] = str(data.get("subpath", "")).strip()
            push_state(ctx)
            return

        if action == "openFile":
            sel = _find_project(state_box["selected_id"])
            rel = str(data.get("relPath", "")).strip()
            if sel and rel:
                root = expand_path(sel["path"]).resolve()
                target = (root / rel).resolve()
                try:
                    target.relative_to(root)
                    ok, msg = open_user_path(str(target))
                    push_state(ctx, toast=msg if not ok else f"Opened {target.name}")
                except ValueError:
                    push_state(ctx, toast="Blocked path outside project root")
            return

        if action == "addNote":
            title = str(data.get("title", "")).strip()
            if not title:
                return
            body = str(data.get("body", "")).strip()
            deadline = str(data.get("deadline_at", "")).strip()
            priority = str(data.get("priority", "normal")).strip().lower()
            if priority not in ("low", "normal", "high", "critical"):
                priority = "normal"
            takeover = bool(data.get("show_in_boot_takeover", True))
            sel = _find_project(state_box["selected_id"])
            pid = sel["id"] if sel else "general"
            ppath = sel["path"] if sel else ""
            now = _utc_now_iso()
            st["notes"].insert(
                0,
                {
                    "id": f"note-{uuid.uuid4().hex[:8]}",
                    "project_id": pid,
                    "project_path": ppath,
                    "title": title,
                    "body": body,
                    "tags": [],
                    "priority": priority,
                    "status": "active",
                    "pinned": True,
                    "show_in_boot_takeover": takeover,
                    "editor_override": "",
                    "created_at": now,
                    "updated_at": now,
                    "deadline_at": deadline,
                    "reminder_at": "",
                    "notify_lead_minutes": [1440, 60, 15],
                    "notified_offsets": [],
                },
            )
            if sel:
                sel["last_saved_at"] = now
            save_devifer_store(st)
            push_state(ctx, toast="Saved Dev Note")
            return

        if action == "toggleNoteDone":
            nid = str(data.get("id", "")).strip()
            for n in st["notes"]:
                if n["id"] == nid:
                    n["status"] = "active" if n["status"] == "done" else "done"
                    n["updated_at"] = _utc_now_iso()
                    break
            save_devifer_store(st)
            push_state(ctx)
            return

        if action == "toggleNoteTakeover":
            nid = str(data.get("id", "")).strip()
            for n in st["notes"]:
                if n["id"] == nid:
                    n["show_in_boot_takeover"] = not bool(n.get("show_in_boot_takeover"))
                    n["updated_at"] = _utc_now_iso()
                    break
            save_devifer_store(st)
            push_state(ctx, toast="Updated Boot Takeover pin")
            return

        if action == "deleteNote":
            nid = str(data.get("id", "")).strip()
            st["notes"] = [n for n in st["notes"] if n["id"] != nid]
            save_devifer_store(st)
            push_state(ctx, toast="Deleted note")
            return

        if action == "testNotify":
            sel = _find_project(state_box["selected_id"])
            name = sel["name"] if sel else "workspace"
            title = str(data.get("title", "")).strip() or f"Reminder: {name}"
            body = str(data.get("body", "")).strip() or "Devifer reminder"
            trigger_os_notification(title, body, "normal")
            push_state(ctx, toast="Reminder sent")
            return

        if action == "setDefaultEditor":
            ed_id = str(data.get("editorId", "")).strip()
            st["defaultEditor"] = ed_id
            save_devifer_store(st)
            sync_default_editor_to_commands(ed_id)
            push_state(ctx, toast=f"Default editor: {ed_id or 'Ask (Dropdown)'}")
            return

        if action == "openWithEditor":
            sel = _find_project(state_box["selected_id"])
            ed_id = str(data.get("editorId", "")).strip() or st.get("defaultEditor", "")
            if sel is None:
                push_state(ctx, toast="Select a project first")
                return
            editor = next((e for e in st["editors"] if e["id"] == ed_id), None)
            if editor is None and st["editors"]:
                editor = st["editors"][0]
            ok, msg = launch_project_in_editor(sel["path"], editor)
            if ok:
                sel["last_opened_at"] = _utc_now_iso()
                save_devifer_store(st)
            push_state(ctx, toast=msg)
            return

        if action == "updateDescription":
            sel = _find_project(state_box["selected_id"])
            desc = str(data.get("description", "")).strip()
            if sel is not None and desc:
                sel["description"] = desc
                sel["last_saved_at"] = _utc_now_iso()
                save_devifer_store(st)
                push_state(ctx, toast="Saved project description")
            return

        if action == "addFolder":
            raw_path = str(data.get("path", "")).strip()
            desc = str(data.get("description", "")).strip() or "Local project folder"
            p = expand_path(raw_path)
            if not raw_path or not p.is_dir():
                push_state(ctx, toast=f"Folder not found: {raw_path}")
                return
            resolved = str(p.resolve())
            existing = next((x for x in st["projects"] if x.get("path") == resolved), None)
            if existing is not None:
                state_box["selected_id"] = existing["id"]
                state_box["subpath"] = ""
                push_state(ctx, toast=f"Focused {existing['name']}")
                return
            pid = f"{p.name.lower()}-{uuid.uuid4().hex[:4]}"
            now = _utc_now_iso()
            st["projects"].insert(
                0,
                {
                    "id": pid,
                    "name": p.name,
                    "path": resolved,
                    "displayPath": raw_path,
                    "description": desc,
                    "git_remote": read_git_remote(p),
                    "branch": read_git_branch(p),
                    "stack": "Workspace",
                    "exists": True,
                    "default_editor": "",
                    "last_opened_at": now,
                    "last_saved_at": now,
                    "pinned": False,
                },
            )
            save_devifer_store(st)
            state_box["selected_id"] = pid
            state_box["subpath"] = ""
            push_state(ctx, toast=f"Added {p.name}")
            return

        if action == "openUrl":
            url = str(data.get("url", "")).strip()
            if url.startswith(("https://", "http://")):
                if not _spawn_detached(["juno-browser", url]):
                    _spawn_detached(["xdg-open", url])
                push_state(ctx, toast="Opened remote in Zen Browser")
            return

        if action == "openTerminal":
            sel = _find_project(state_box["selected_id"])
            if sel and sel.get("path") and expand_path(sel["path"]).is_dir():
                if not _spawn_detached(["juno-terminal", "--cwd", str(expand_path(sel["path"]).resolve())]):
                    launch_app("terminal")
            else:
                launch_app("terminal")
            return

        if action == "refresh":
            state_box["store"] = load_devifer_store()
            push_state(ctx, toast="Refreshed projects & notes")
            return

    return run_floating_webkit_app(
        app_id="org.junoos.devifer",
        title="Devifer",
        glyph="",
        html_file=WEB_DIR / "devifer.html",
        width=960,
        height=640,
        initial_badge="Workspace",
        app_theme_key="devifer",
        on_js_message=on_js_message,
        on_ready=on_ready,
    )


if __name__ == "__main__":
    raise SystemExit(main())
