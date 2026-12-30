"""Juno OS 1.0 Phase 4 — Devifer 3-Pane Code-Project Explorer Backend (`devifer_backend.py`).

100% Python stdlib, schema-compatible with `~/.local/share/juno/devifer/notes.toml`
(`shell-rust/schemas/devifer-notes.toml`) and `~/.config/juno/commands.toml`
(`shell-rust/schemas/commands.toml`). Zero external dependencies, zero secrets stored or logged.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
import tomllib
from typing import Any
import uuid

from host.config import (
    DEFAULT_DEVIFER_NOTES,
    expand_path,
    patch_toml_keys,
    sanitize_child_env,
)
from host.system_bridge import _spawn_detached, launch_app, open_user_path

DEFAULT_COMMANDS_TOML = "~/.config/juno/commands.toml"

DEFAULT_EDITORS: list[dict[str, Any]] = [
    {
        "id": "code",
        "label": "VS Code",
        "command": "code",
        "args": ["{project_path}"],
        "run_in_terminal": False,
    },
    {
        "id": "zed",
        "label": "Zed",
        "command": "zed",
        "args": ["{project_path}"],
        "run_in_terminal": False,
    },
    {
        "id": "nvim",
        "label": "Neovim (Juno Terminal)",
        "command": "nvim",
        "args": ["{project_path}"],
        "run_in_terminal": True,
    },
    {
        "id": "juno-terminal",
        "label": "Juno Terminal",
        "command": "juno-terminal",
        "args": ["--cwd", "{project_path}"],
        "run_in_terminal": False,
    },
    {
        "id": "files",
        "label": "Files",
        "command": "xdg-open",
        "args": ["{project_path}"],
        "run_in_terminal": False,
    },
]

DEFAULT_PROBE_API_VARS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _toml_str(val: str) -> str:
    escaped = str(val or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _toml_str_list(items: list[str]) -> str:
    return "[" + ", ".join(_toml_str(x) for x in items) + "]"


def _toml_int_list(items: list[int]) -> str:
    return "[" + ", ".join(str(int(x)) for x in items) + "]"


def redact_secret(raw: str) -> str:
    """Redact API secret values strictly to prefix + mask + last 4 chars (never print raw secrets)."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return "(unset)"
    if len(cleaned) <= 6:
        return "****"
    return f"{cleaned[:3]}****{cleaned[-4:]}"


def normalize_git_remote(raw: str) -> str:
    trimmed = (raw or "").strip()
    if trimmed.startswith("git@github.com:"):
        repo = trimmed[len("git@github.com:") :].removesuffix(".git")
        return f"https://github.com/{repo}"
    if trimmed.startswith("ssh://git@github.com/"):
        repo = trimmed[len("ssh://git@github.com/") :].removesuffix(".git")
        return f"https://github.com/{repo}"
    return trimmed.removesuffix(".git")


def read_git_branch(project_dir: Path) -> str:
    head_file = project_dir / ".git" / "HEAD"
    if not head_file.is_file():
        return ""
    try:
        raw = head_file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    if raw.startswith("ref: refs/heads/"):
        return raw[len("ref: refs/heads/") :]
    if raw.startswith("ref: "):
        return raw[len("ref: ") :]
    return raw[:7] if len(raw) >= 7 else ""


def read_git_remote(project_dir: Path) -> str:
    cfg_file = project_dir / ".git" / "config"
    if not cfg_file.is_file():
        return ""
    try:
        lines = cfg_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    in_origin = False
    for line in lines:
        t = line.strip()
        if t.startswith("["):
            in_origin = t == '[remote "origin"]'
            continue
        if in_origin and t.startswith("url") and "=" in t:
            return normalize_git_remote(t.split("=", 1)[1].strip())
    return ""


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_devifer_commands_config(commands_path: Path | None = None) -> dict[str, Any]:
    path = commands_path or expand_path(DEFAULT_COMMANDS_TOML)
    data = _read_toml(path)
    dev_sec = data.get("dev_projects", {}) if isinstance(data.get("dev_projects"), dict) else {}
    api_sec = data.get("api_inspector", {}) if isinstance(data.get("api_inspector"), dict) else {}

    scan_roots = [str(r).strip() for r in dev_sec.get("scan_roots", ["~/Dev"]) if str(r).strip()]
    if not scan_roots:
        scan_roots = ["~/Dev"]

    raw_editors = dev_sec.get("editors", [])
    editors: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    if isinstance(raw_editors, list):
        for item in raw_editors:
            if not isinstance(item, dict):
                continue
            eid = str(item.get("id", "")).strip()
            cmd = str(item.get("command", "")).strip()
            if not eid or not cmd or eid in seen_ids:
                continue
            seen_ids.add(eid)
            editors.append(
                {
                    "id": eid,
                    "label": str(item.get("label", eid)).strip() or eid,
                    "command": cmd,
                    "args": [str(a) for a in (item.get("args") or ["{project_path}"])],
                    "run_in_terminal": bool(item.get("run_in_terminal", False)),
                }
            )
    for fallback in DEFAULT_EDITORS:
        if fallback["id"] not in seen_ids:
            seen_ids.add(fallback["id"])
            editors.append(dict(fallback))

    probe_vars = [
        str(v).strip() for v in api_sec.get("probe_env_vars", DEFAULT_PROBE_API_VARS) if str(v).strip()
    ]
    return {
        "scan_roots": scan_roots,
        "default_editor": str(dev_sec.get("default_editor", "")).strip(),
        "editors": editors,
        "probe_env_vars": probe_vars or list(DEFAULT_PROBE_API_VARS),
    }


def _slugify_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", (name or "").strip()).strip("-").lower()
    return slug or f"proj-{uuid.uuid4().hex[:6]}"


def _display_path(raw: str, home: Path) -> str:
    p = expand_path(raw)
    try:
        rel = p.resolve().relative_to(home.resolve())
        return "~/" + str(rel).replace("\\", "/") if str(rel) != "." else "~"
    except Exception:
        return str(p).replace("\\", "/")


def _infer_project_stack(project_dir: Path) -> str:
    markers: list[str] = []
    if (project_dir / "Cargo.toml").is_file():
        markers.append("Rust")
    if (project_dir / "pyproject.toml").is_file() or (project_dir / "requirements.txt").is_file():
        markers.append("Python")
    if (project_dir / "package.json").is_file():
        markers.append("Node / JS")
    if (project_dir / "os-base").is_dir() and (project_dir / "juno-shell-ui").is_dir():
        markers.append("Juno OS")
    if (project_dir / "go.mod").is_file():
        markers.append("Go")
    if not markers:
        return "Workspace"
    return " · ".join(markers[:3])


def load_devifer_store(
    *,
    notes_path: Path | None = None,
    commands_path: Path | None = None,
    home_dir: Path | None = None,
) -> dict[str, Any]:
    """Load persistent Devifer notes/projects TOML merged with auto-discovered local git repos."""
    home = home_dir or Path.home()
    n_path = notes_path or expand_path(DEFAULT_DEVIFER_NOTES)
    raw = _read_toml(n_path)
    cmd_cfg = load_devifer_commands_config(commands_path)

    ed_sec = raw.get("editor_integration", {}) if isinstance(raw.get("editor_integration"), dict) else {}
    default_editor = str(ed_sec.get("default_editor", "")).strip() or cmd_cfg["default_editor"]

    projects: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()

    for item in raw.get("projects", []) if isinstance(raw.get("projects"), list) else []:
        if not isinstance(item, dict):
            continue
        p_raw = str(item.get("path", "")).strip()
        p_id = str(item.get("id", "")).strip() or _slugify_id(str(item.get("name", "")))
        p_name = str(item.get("name", p_id)).strip() or p_id
        p_resolved = expand_path(p_raw) if p_raw else Path()
        norm_key = str(p_resolved.resolve()) if p_raw and p_resolved.exists() else p_raw
        if p_id in seen_ids:
            continue
        seen_ids.add(p_id)
        if norm_key:
            seen_paths.add(norm_key)
        projects.append(
            {
                "id": p_id,
                "name": p_name,
                "path": p_raw,
                "displayPath": _display_path(p_raw, home) if p_raw else "",
                "description": str(item.get("description", "")).strip() or "Local project folder",
                "git_remote": str(item.get("git_remote", "")).strip()
                or (read_git_remote(p_resolved) if p_raw and p_resolved.is_dir() else ""),
                "branch": read_git_branch(p_resolved) if p_raw and p_resolved.is_dir() else "",
                "stack": _infer_project_stack(p_resolved) if p_raw and p_resolved.is_dir() else "Workspace",
                "exists": bool(p_raw and p_resolved.is_dir()),
                "default_editor": str(item.get("default_editor", "")).strip(),
                "last_opened_at": str(item.get("last_opened_at", "")).strip(),
                "last_saved_at": str(item.get("last_saved_at", "")).strip(),
                "pinned": bool(item.get("pinned", False)),
            }
        )

    # Auto-discover folders under scan_roots (e.g., ~/Dev) + direct git repos in ~ (e.g., ~/juno_os)
    skip_names = {"target", "node_modules", "__pycache__", "isos", "Downloads", "Pictures", "Videos", "Music"}

    def _register_dir(d: Path, desc_default: str = "Local code repository") -> None:
        try:
            resolved = str(d.resolve())
        except OSError:
            return
        if resolved in seen_paths:
            return
        pid = _slugify_id(d.name)
        while pid in seen_ids:
            pid = f"{pid}-2"
        seen_paths.add(resolved)
        seen_ids.add(pid)
        try:
            mtime_iso = datetime.fromtimestamp(d.stat().st_mtime, tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        except OSError:
            mtime_iso = ""
        projects.append(
            {
                "id": pid,
                "name": d.name,
                "path": resolved,
                "displayPath": _display_path(resolved, home),
                "description": desc_default,
                "git_remote": read_git_remote(d),
                "branch": read_git_branch(d),
                "stack": _infer_project_stack(d),
                "exists": True,
                "default_editor": "",
                "last_opened_at": "",
                "last_saved_at": mtime_iso,
                "pinned": False,
            }
        )

    for raw_root in [*cmd_cfg["scan_roots"], "~/Projects"]:
        root = expand_path(raw_root)
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for child in entries:
            if child.is_dir() and not child.name.startswith(".") and child.name not in skip_names:
                _register_dir(child, "Discovered project folder")

    # Also auto-discover direct git repositories sitting in $HOME (like ~/juno_os in VM)
    if home.is_dir():
        try:
            for child in sorted(home.iterdir(), key=lambda p: p.name.lower()):
                if (
                    child.is_dir()
                    and not child.name.startswith(".")
                    and child.name not in skip_names
                    and (child / ".git").exists()
                ):
                    _register_dir(child, "Local git repository")
        except OSError:
            pass

    projects.sort(key=lambda p: (not p["pinned"], p["name"].lower()))

    notes: list[dict[str, Any]] = []
    for item in raw.get("notes", []) if isinstance(raw.get("notes"), list) else []:
        if not isinstance(item, dict):
            continue
        nid = str(item.get("id", "")).strip() or f"note-{uuid.uuid4().hex[:8]}"
        notes.append(
            {
                "id": nid,
                "project_id": str(item.get("project_id", "")).strip(),
                "project_path": str(item.get("project_path", "")).strip(),
                "title": str(item.get("title", "Dev Note")).strip() or "Dev Note",
                "body": str(item.get("body", "")).strip(),
                "tags": [str(t) for t in (item.get("tags") or [])],
                "priority": str(item.get("priority", "normal")).strip().lower() or "normal",
                "status": str(item.get("status", "active")).strip().lower() or "active",
                "pinned": bool(item.get("pinned", True)),
                "show_in_boot_takeover": bool(item.get("show_in_boot_takeover", True)),
                "editor_override": str(item.get("editor_override", "")).strip(),
                "created_at": str(item.get("created_at", "")).strip(),
                "updated_at": str(item.get("updated_at", "")).strip(),
                "deadline_at": str(item.get("deadline_at", "")).strip(),
                "reminder_at": str(item.get("reminder_at", "")).strip(),
                "notify_lead_minutes": [int(x) for x in (item.get("notify_lead_minutes") or [1440, 60, 15])],
                "notified_offsets": [int(x) for x in (item.get("notified_offsets") or [])],
            }
        )

    return {
        "defaultEditor": default_editor,
        "editors": cmd_cfg["editors"],
        "projects": projects,
        "notes": notes,
        "probeEnvVars": cmd_cfg["probe_env_vars"],
    }


def save_devifer_store(store: dict[str, Any], notes_path: Path | None = None) -> bool:
    """Atomically persist Devifer projects, notes, and default editor to `notes.toml` (LF-only)."""
    target = notes_path or expand_path(DEFAULT_DEVIFER_NOTES)
    target.parent.mkdir(parents=True, exist_ok=True)
    now = _utc_now_iso()

    lines: list[str] = [
        "# Juno OS Devifer Project Notes, Reminders & Boot Takeover Store",
        "# Zero passwords, API keys, or secrets are stored here.",
        "schema_version = 1",
        "",
        "[metadata]",
        f"updated_at = {_toml_str(now)}",
        'commands_config = "~/.config/juno/commands.toml"',
        'boot_config = "~/.config/juno/boot.toml"',
        "",
        "[editor_integration]",
        f'default_editor = {_toml_str(str(store.get("defaultEditor", "")))}',
        "prompt_open_with_when_unset = true",
        "remember_per_project_override = true",
        "sync_with_commands_toml = true",
        "",
        "[notifications]",
        "enabled = true",
        'backend = "org.freedesktop.Notifications"',
        'app_name = "Devifer"',
        "check_interval_s = 60",
        "default_lead_minutes = [1440, 60, 15]",
        "overdue_repeat_minutes = 0",
        'click_action = "open_devifer_project"',
        "quiet_on_fullscreen = true",
        "respect_dnd = true",
        "",
        "[boot_takeover]",
        "enabled = true",
        "cover_whole_command_panel = true",
        'trigger_when = "active_or_upcoming"',
        "upcoming_window_hours = 72",
        "include_overdue = true",
        "max_visible_cards = 8",
        "",
    ]

    for proj in store.get("projects", []):
        lines.extend(
            [
                "[[projects]]",
                f'id = {_toml_str(str(proj.get("id", "")))}',
                f'name = {_toml_str(str(proj.get("name", "")))}',
                f'path = {_toml_str(str(proj.get("path", "")))}',
                f'description = {_toml_str(str(proj.get("description", "")))}',
                f'git_remote = {_toml_str(str(proj.get("git_remote", "")))}',
                f'default_editor = {_toml_str(str(proj.get("default_editor", "")))}',
                f'last_opened_at = {_toml_str(str(proj.get("last_opened_at", "")))}',
                f'last_saved_at = {_toml_str(str(proj.get("last_saved_at", "")))}',
                f'pinned = {"true" if proj.get("pinned") else "false"}',
                "",
            ]
        )

    for note in store.get("notes", []):
        lines.extend(
            [
                "[[notes]]",
                f'id = {_toml_str(str(note.get("id", "")))}',
                f'project_id = {_toml_str(str(note.get("project_id", "")))}',
                f'project_path = {_toml_str(str(note.get("project_path", "")))}',
                f'title = {_toml_str(str(note.get("title", "")))}',
                f'body = {_toml_str(str(note.get("body", "")))}',
                f'tags = {_toml_str_list(list(note.get("tags") or []))}',
                f'priority = {_toml_str(str(note.get("priority", "normal")))}',
                f'status = {_toml_str(str(note.get("status", "active")))}',
                f'pinned = {"true" if note.get("pinned") else "false"}',
                f'show_in_boot_takeover = {"true" if note.get("show_in_boot_takeover") else "false"}',
                f'editor_override = {_toml_str(str(note.get("editor_override", "")))}',
                f'created_at = {_toml_str(str(note.get("created_at", now)))}',
                f'updated_at = {_toml_str(str(note.get("updated_at", now)))}',
                f'deadline_at = {_toml_str(str(note.get("deadline_at", "")))}',
                f'reminder_at = {_toml_str(str(note.get("reminder_at", "")))}',
                f'notify_lead_minutes = {_toml_int_list(list(note.get("notify_lead_minutes") or [1440, 60, 15]))}',
                f'notified_offsets = {_toml_int_list(list(note.get("notified_offsets") or []))}',
                "",
            ]
        )

    tmp = target.with_suffix(".toml.juno.tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return True


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def list_project_files(project_path: str, rel_subpath: str = "", limit: int = 120) -> dict[str, Any]:
    """Safely browse directories inside a project root (prevents traversal outside root)."""
    root = expand_path(project_path)
    if not root.is_dir():
        return {"ok": False, "subpath": "", "entries": [], "error": "Folder not found on disk"}

    root_res = root.resolve()
    clean_rel = (rel_subpath or "").strip().strip("/\\")
    target = (root_res / clean_rel).resolve() if clean_rel else root_res
    try:
        target.relative_to(root_res)
    except ValueError:
        target = root_res
        clean_rel = ""

    if not target.is_dir():
        target = root_res
        clean_rel = ""

    entries: list[dict[str, Any]] = []
    try:
        raw_items = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        raw_items = []

    for p in raw_items:
        if p.name in (".git", "__pycache__", "node_modules", "target"):
            continue
        is_dir = p.is_dir()
        size_str = "Folder"
        mtime_str = ""
        try:
            st = p.stat()
            if not is_dir:
                size_str = _format_size(st.st_size)
            mtime_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        except OSError:
            pass
        rel_item = str(p.resolve().relative_to(root_res)).replace("\\", "/")
        entries.append(
            {
                "name": p.name,
                "relPath": rel_item,
                "isDir": is_dir,
                "size": size_str,
                "modified": mtime_str,
            }
        )
        if len(entries) >= limit:
            break

    return {
        "ok": True,
        "subpath": str(target.relative_to(root_res)).replace("\\", "/") if target != root_res else "",
        "entries": entries,
    }


def launch_project_in_editor(
    project_path: str,
    editor: dict[str, Any] | None,
) -> tuple[bool, str]:
    """Launch a project directory in the chosen editor safely (never invokes a shell)."""
    target = expand_path(project_path)
    if not target.is_dir():
        return False, f"Project folder does not exist: {project_path}"
    resolved = str(target.resolve())

    if not editor:
        return launch_app("terminal")

    eid = str(editor.get("id", "")).strip().lower()
    if eid == "files":
        return open_user_path(resolved)

    cmd = str(editor.get("command", "")).strip()
    args = [str(a).replace("{project_path}", resolved) for a in (editor.get("args") or [resolved])]
    run_in_term = bool(editor.get("run_in_terminal", False))

    if run_in_term:
        if _spawn_detached(["juno-terminal", "--cwd", resolved, "-e", cmd, *args]):
            return True, f"Opened in {editor.get('label', cmd)}"
        if _spawn_detached(["foot", "-D", resolved, "-e", cmd, *args]):
            return True, f"Opened in {editor.get('label', cmd)}"
        return False, f"Terminal not found for {cmd}"

    if _spawn_detached([cmd, *args]):
        return True, f"Opened in {editor.get('label', cmd)}"
    return False, f"Editor '{cmd}' is not installed on PATH"


def trigger_os_notification(title: str, body: str, urgency: str = "normal") -> bool:
    """Dispatch a real desktop notification via juno-shell-ui and notify-send."""
    sent = False
    for argv in (
        ["juno-shell-ui", "--notify", title, body],
        ["notify-send", "--app-name=Devifer", f"--urgency={urgency}", title, body],
    ):
        if _spawn_detached(argv):
            sent = True
    return sent


def inspect_apg_redacted(probe_vars: list[str] | tuple[str, ...] = DEFAULT_PROBE_API_VARS) -> list[dict[str, str]]:
    """Inspect configured AI provider env vars with mandatory secret redaction."""
    out: list[dict[str, str]] = []
    for var in probe_vars:
        val = os.environ.get(var, "")
        out.append(
            {
                "name": var,
                "status": "configured" if val.strip() else "unset",
                "masked": redact_secret(val) if val.strip() else "(unset)",
            }
        )
    return out


def sync_default_editor_to_commands(editor_id: str, commands_path: Path | None = None) -> bool:
    path = commands_path or expand_path(DEFAULT_COMMANDS_TOML)
    if not path.is_file():
        return False
    try:
        return patch_toml_keys(path, {"dev_projects": {"default_editor": editor_id}})
    except Exception:
        return False
