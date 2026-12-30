#!/usr/bin/env python3
"""Juno OS 1.0 — Cloud Updates CLI & Smart Diff Updater (`juno-update`).

Subcommands:
  check     Lightweight read-only remote check (`git ls-remote`, zero idle RAM)
  apply     Timeshift pre-update snapshot -> `git merge --ff-only` -> redeploy ONLY changed layers
  status    Show installed version/commit, channel, last checked time, and rollback snapshot
  rollback  Preview or restore a pre-update Timeshift rsync snapshot (requires `--confirm`)

Flags:
  --dry-run                Report planned actions without modifying git, disk, or system services
  --with-system            Also run `apt-get update && apt-get upgrade -y` + `flatpak update -y`
  --channel <stable|dev>   Track semver release tags (`stable`) or branch commits (`dev`)
  --confirm                Required to execute `timeshift --restore` in `rollback`
  --json                   Structured JSON output

Hard guardrails (`rules.md`):
  - Zero writes to `vendor/juno_v2` (read-only submodule; frontend builds strictly out-of-tree).
  - Zero hardcoded passwords, API tokens, or credentials.
  - Never silently overwrite `/etc` tweaks when `os-base/**` changes (review summary only).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Callable, Iterable
import urllib.request

UI_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from host.config import sanitize_child_env  # noqa: E402
from host.ipc import is_daemon_running  # noqa: E402

DEFAULT_VERSION_JSON = "~/.config/juno/version.json"
VALID_CHANNELS = ("stable", "dev")
SEMVER_TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")
BRIDGE_HEALTH_URL = "http://127.0.0.1:8000/api/health"


def default_version_path() -> Path:
    return Path(os.path.expanduser(DEFAULT_VERSION_JSON))


def resolve_repo_root(explicit: str | Path | None = None) -> Path:
    if explicit:
        return Path(os.path.expanduser(str(explicit))).resolve()
    env_repo = os.environ.get("JUNO_OS_REPO", "").strip()
    if env_repo:
        return Path(os.path.expanduser(env_repo)).resolve()
    return DEFAULT_REPO_ROOT


def parse_semver_tuple(tag: str) -> tuple[int, int, int] | None:
    m = SEMVER_TAG_RE.match((tag or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def pick_latest_semver_tag(ls_remote_output: str) -> tuple[str, str] | None:
    """Parse `git ls-remote --tags origin` output and return `(tag_name, commit_sha)` for highest semver."""
    tag_shas: dict[str, str] = {}
    for line in (ls_remote_output or "").splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        sha, ref = parts[0], parts[1]
        if not ref.startswith("refs/tags/"):
            continue
        raw_tag = ref[len("refs/tags/") :]
        if raw_tag.endswith("^{}"):
            # Peeled annotated tag commit SHA takes precedence over tag object SHA
            base_tag = raw_tag[:-3]
            if parse_semver_tuple(base_tag) is not None:
                tag_shas[base_tag] = sha
        else:
            if parse_semver_tuple(raw_tag) is not None and raw_tag not in tag_shas:
                tag_shas[raw_tag] = sha

    if not tag_shas:
        return None
    best_tag = max(tag_shas.keys(), key=lambda t: parse_semver_tuple(t) or (0, 0, 0))
    return best_tag, tag_shas[best_tag]


def parse_ls_remote_branch(ls_remote_output: str, branch: str) -> str | None:
    target_ref = f"refs/heads/{branch}"
    for line in (ls_remote_output or "").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == target_ref:
            return parts[0]
    return None


def find_vendor_juno_v2_paths(changed_paths: Iterable[str]) -> list[str]:
    """Return any changed git paths that touch read-only `vendor/juno_v2`."""
    offending: list[str] = []
    for raw in changed_paths:
        p = str(raw or "").strip().replace("\\", "/").lstrip("./")
        if p == "vendor/juno_v2" or p.startswith("vendor/juno_v2/"):
            offending.append(p)
    return offending


def detect_changed_layers(changed_paths: Iterable[str]) -> dict[str, list[str]]:
    """Map changed git file paths to affected Juno OS deployment layers."""
    layers: dict[str, list[str]] = {
        "juno-shell-ui": [],
        "shell-rust": [],
        "juno-bridge": [],
        "os-base": [],
        "other": [],
    }
    for raw in changed_paths:
        p = str(raw or "").strip().replace("\\", "/").lstrip("./")
        if not p:
            continue
        if p.startswith("juno-shell-ui/"):
            layers["juno-shell-ui"].append(p)
        elif p.startswith("shell-rust/"):
            layers["shell-rust"].append(p)
        elif p.startswith("juno-bridge/") or p == "vendor/juno_v2" or p.startswith("vendor/juno_v2/"):
            layers["juno-bridge"].append(p)
        elif p.startswith("os-base/"):
            layers["os-base"].append(p)
        else:
            layers["other"].append(p)
    return {k: v for k, v in layers.items() if v}


def build_deploy_plan(
    changed_layers: dict[str, list[str]],
    repo_root: Path,
    *,
    with_system: bool = False,
) -> list[dict[str, Any]]:
    """Construct ordered deploy steps strictly for the changed layers."""
    steps: list[dict[str, Any]] = []
    if "juno-shell-ui" in changed_layers:
        steps.append(
            {
                "layer": "juno-shell-ui",
                "description": "Redeploy Liquid Glass shell wrappers and assets",
                "argv": ["sudo", "bash", str(repo_root / "juno-shell-ui" / "setup-in-vm.sh"), "--skip-apt"],
            }
        )
    if "shell-rust" in changed_layers:
        steps.append(
            {
                "layer": "shell-rust",
                "description": "Rebuild Rust binaries (`jn`, `juno-shell`, `juno-lock`, `devifer`)",
                "argv": [
                    "cargo",
                    "build",
                    "--release",
                    "--manifest-path",
                    str(repo_root / "shell-rust" / "Cargo.toml"),
                ],
            }
        )
        steps.append(
            {
                "layer": "shell-rust-install",
                "description": "Install updated Rust binaries via shell-rust/build-in-vm.sh --skip-apt",
                "argv": ["sudo", "bash", str(repo_root / "shell-rust" / "build-in-vm.sh"), "--skip-apt"],
            }
        )
    if "juno-bridge" in changed_layers:
        steps.append(
            {
                "layer": "juno-bridge",
                "description": "Rebuild juno-bridge frontend out-of-tree (read-only vendor/juno_v2)",
                "argv": ["bash", str(repo_root / "juno-bridge" / "scripts" / "build-frontend-out-of-tree.sh")],
            }
        )
        steps.append(
            {
                "layer": "juno-bridge-restart",
                "description": "Restart shared loopback juno-bridge.service",
                "argv": ["systemctl", "--user", "restart", "juno-bridge.service"],
            }
        )
    if with_system:
        steps.append(
            {
                "layer": "system-apt",
                "description": "Upgrade Debian 13 packages (apt update && apt upgrade -y)",
                "argv": ["sudo", "bash", "-c", "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y"],
            }
        )
        steps.append(
            {
                "layer": "system-flatpak",
                "description": "Update Flatpak apps (Zen Browser, etc.)",
                "argv": ["flatpak", "update", "-y"],
            }
        )
    return steps


def build_rollback_command(snapshot_name: str) -> list[str]:
    """Generate the exact Timeshift rsync restore command for a pre-update snapshot."""
    clean = str(snapshot_name or "").strip()
    if not clean:
        raise ValueError("No Timeshift snapshot specified or recorded in version.json")
    return ["sudo", "timeshift", "--restore", "--snapshot", clean, "--yes"]


def default_version_record() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "version": "1.0.0-dev",
        "commit": "",
        "channel": "stable",
        "target_ref": "",
        "remote_commit": "",
        "update_available": False,
        "changed_layers": [],
        "last_checked": "",
        "updated_at": "",
        "pre_update_snapshot": "",
    }


def read_version_json(path: Path | None = None) -> dict[str, Any]:
    target = path or default_version_path()
    base = default_version_record()
    if not target.is_file():
        return base
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            base.update(raw)
    except Exception:
        pass
    if base.get("channel") not in VALID_CHANNELS:
        base["channel"] = "stable"
    return base


def write_version_json(data: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Atomically persist `~/.config/juno/version.json` with `0o600` permissions."""
    merged = default_version_record()
    merged.update(data)
    if merged.get("channel") not in VALID_CHANNELS:
        merged["channel"] = "stable"
    target = path or default_version_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    payload = (json.dumps(merged, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return merged


def _default_run_cmd(argv: list[str], cwd: Path | None = None, timeout: float = 120.0) -> tuple[int, str, str]:
    try:
        res = subprocess.run(
            argv,
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
            env=sanitize_child_env(),
        )
        return int(res.returncode), (res.stdout or "").strip(), (res.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", f"command not found: {argv[0]}"
    except Exception as exc:
        return 1, "", str(exc)


def _default_check_bridge_health(url: str = BRIDGE_HEALTH_URL) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return int(getattr(resp, "status", 0)) == 200
    except Exception:
        return False


def _default_check_shell_health() -> bool:
    return is_daemon_running()


def _default_which(name: str) -> str | None:
    return shutil.which(name)


def _default_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class UpdateOps:
    """Injectable OS/git hooks for deterministic unit testing."""

    run_cmd: Callable[[list[str], Path | None, float], tuple[int, str, str]] = _default_run_cmd
    check_bridge_health: Callable[[], bool] = _default_check_bridge_health
    check_shell_health: Callable[[], bool] = _default_check_shell_health
    which: Callable[[str], str | None] = _default_which
    now_iso: Callable[[], str] = _default_now_iso


def _local_git_info(repo: Path, ops: UpdateOps) -> dict[str, str]:
    rc_sha, sha, _ = ops.run_cmd(["git", "rev-parse", "--short=7", "HEAD"], repo, 10.0)
    rc_full, full_sha, _ = ops.run_cmd(["git", "rev-parse", "HEAD"], repo, 10.0)
    rc_br, branch, _ = ops.run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo, 10.0)
    rc_tag, desc, _ = ops.run_cmd(["git", "describe", "--tags", "--abbrev=0"], repo, 10.0)
    return {
        "short_sha": sha if rc_sha == 0 else "",
        "full_sha": full_sha if rc_full == 0 else "",
        "branch": branch if rc_br == 0 and branch != "HEAD" else "main",
        "version": desc if rc_tag == 0 and desc else f"1.0.0-{sha or 'local'}",
    }


def check_for_updates(
    *,
    channel: str = "stable",
    dry_run: bool = False,
    repo_root: Path | None = None,
    version_path: Path | None = None,
    ops: UpdateOps | None = None,
) -> dict[str, Any]:
    """Perform a lightweight read-only check against `origin` via `git ls-remote`."""
    op = ops or UpdateOps()
    repo = resolve_repo_root(repo_root)
    ch = channel if channel in VALID_CHANNELS else "stable"
    prev = read_version_json(version_path)
    local = _local_git_info(repo, op)
    now = op.now_iso()

    rc_ls, ls_out, ls_err = op.run_cmd(
        ["git", "ls-remote", "--tags", "--heads", "origin"], repo, 20.0
    )
    if rc_ls != 0:
        return {
            "ok": False,
            "error": ls_err or "Could not contact origin via git ls-remote",
            "channel": ch,
            "dry_run": dry_run,
            "version": local["version"] or prev["version"],
            "commit": local["short_sha"] or prev["commit"],
            "update_available": False,
        }

    target_ref = ""
    remote_sha = ""
    note = ""
    if ch == "stable":
        picked = pick_latest_semver_tag(ls_out)
        if picked is not None:
            target_ref, remote_sha = picked
        else:
            branch = local["branch"]
            remote_sha = parse_ls_remote_branch(ls_out, branch) or ""
            target_ref = f"origin/{branch}"
            note = "No semver release tags found on origin; compared against active branch."
    else:
        branch = local["branch"]
        remote_sha = parse_ls_remote_branch(ls_out, branch) or ""
        target_ref = f"origin/{branch}"

    remote_short = remote_sha[:7] if remote_sha else ""
    update_avail = bool(remote_sha and local["full_sha"] and remote_sha != local["full_sha"])

    record = dict(prev)
    record.update(
        {
            "version": local["version"] or prev["version"],
            "commit": local["short_sha"] or prev["commit"],
            "channel": ch,
            "target_ref": target_ref,
            "remote_commit": remote_short,
            "update_available": update_avail,
            "last_checked": now,
        }
    )

    if not dry_run:
        write_version_json(record, version_path)

    return {
        "ok": True,
        "dry_run": dry_run,
        "channel": ch,
        "version": record["version"],
        "commit": record["commit"],
        "target_ref": target_ref,
        "remote_commit": remote_short,
        "update_available": update_avail,
        "last_checked": now,
        "pre_update_snapshot": record.get("pre_update_snapshot", ""),
        "note": note,
    }


def _is_timeshift_unconfigured_output(stdout: str, stderr: str) -> bool:
    """Detect Timeshift 'unconfigured / no backup device' diagnostics in VM environments."""
    combined = f"{stdout or ''}\n{stderr or ''}".lower()
    markers = (
        "backup device not specified",
        "select backup device",
        "not configured",
        "noiste",
        "first run",
        "device not found",
        "not selected",
    )
    return any(m in combined for m in markers)


def _attempt_auto_rollback(snapshot_name: str, ops: UpdateOps) -> dict[str, Any]:
    """Automatically invoke Timeshift restore when a post-snapshot update step fails."""
    rb = run_rollback(snapshot=snapshot_name, confirm=True, dry_run=False, ops=ops)
    if rb.get("ok"):
        msg = f"Automatic Timeshift rollback to '{snapshot_name}' succeeded."
    else:
        detail = rb.get("error") or f"rc={rb.get('returncode')}"
        msg = f"CRITICAL: Automatic Timeshift rollback to '{snapshot_name}' FAILED ({detail})."
    return {
        "attempted": True,
        "ok": bool(rb.get("ok", False)),
        "snapshot": snapshot_name,
        "command": rb.get("command", []),
        "returncode": rb.get("returncode"),
        "error": rb.get("error", ""),
        "message": msg,
    }


def apply_updates(
    *,
    channel: str = "stable",
    with_system: bool = False,
    dry_run: bool = False,
    allow_no_snapshot: bool = False,
    repo_root: Path | None = None,
    version_path: Path | None = None,
    ops: UpdateOps | None = None,
) -> dict[str, Any]:
    """Fetch origin, detect changed layers, snapshot with Timeshift, ff-merge, and redeploy."""
    op = ops or UpdateOps()
    repo = resolve_repo_root(repo_root)
    ch = channel if channel in VALID_CHANNELS else "stable"
    prev = read_version_json(version_path)
    local = _local_git_info(repo, op)
    now = op.now_iso()
    warnings: list[str] = []

    # 1. Pre-flight cleanliness check
    rc_st, st_out, _ = op.run_cmd(["git", "status", "--porcelain"], repo, 10.0)
    is_dirty = bool(rc_st == 0 and st_out.strip())
    if is_dirty and not dry_run:
        return {
            "ok": False,
            "error": "Working tree has uncommitted changes; commit or stash before running `juno-update apply`.",
            "dirty_files": st_out.splitlines()[:10],
            "dry_run": False,
        }
    if is_dirty and dry_run:
        warnings.append("Working tree has uncommitted changes (live apply would abort until clean).")

    # 2. Fetch remote refs & tags (read-only fetch; skipped only if remote unreachable)
    rc_fetch, _, fetch_err = op.run_cmd(["git", "fetch", "--tags", "origin"], repo, 45.0)
    if rc_fetch != 0:
        return {
            "ok": False,
            "error": fetch_err or "git fetch --tags origin failed",
            "dry_run": dry_run,
        }

    # Resolve target ref
    target_ref = ""
    if ch == "stable":
        rc_tags, tags_out, _ = op.run_cmd(["git", "tag", "--list"], repo, 10.0)
        semver_tags = [t.strip() for t in tags_out.splitlines() if parse_semver_tuple(t.strip())] if rc_tags == 0 else []
        if semver_tags:
            target_ref = max(semver_tags, key=lambda t: parse_semver_tuple(t) or (0, 0, 0))
        else:
            target_ref = f"origin/{local['branch']}"
            warnings.append("No semver release tags found; targeting active remote branch.")
    else:
        target_ref = f"origin/{local['branch']}"

    # 3. Smart diff layer detection
    rc_diff, diff_out, diff_err = op.run_cmd(
        ["git", "diff", "--name-only", f"HEAD..{target_ref}"], repo, 15.0
    )
    if rc_diff != 0:
        return {
            "ok": False,
            "error": diff_err or f"git diff failed for HEAD..{target_ref}",
            "dry_run": dry_run,
        }

    changed_files = [ln.strip() for ln in diff_out.splitlines() if ln.strip()]

    # Hard P0 Guardrail: NEVER touch or submodule-update read-only `vendor/juno_v2`
    vendor_paths = find_vendor_juno_v2_paths(changed_files)
    if vendor_paths:
        return {
            "ok": False,
            "dry_run": dry_run,
            "vendor_violation": True,
            "vendor_paths": vendor_paths,
            "error": (
                "Aborting update: incoming changes touch read-only vendor/juno_v2 "
                f"({', '.join(vendor_paths)}). vendor/juno_v2 must never be modified."
            ),
            "warnings": warnings,
        }

    changed_layers = detect_changed_layers(changed_files)
    deploy_steps = build_deploy_plan(changed_layers, repo, with_system=with_system)
    os_base_review = list(changed_layers.get("os-base", []))

    snapshot_name = f"juno-pre-update-{local['short_sha'] or 'unknown'}"

    if not changed_files and not with_system:
        if not dry_run:
            rec = dict(prev)
            rec.update(
                {
                    "version": local["version"] or prev["version"],
                    "commit": local["short_sha"] or prev["commit"],
                    "channel": ch,
                    "target_ref": target_ref,
                    "update_available": False,
                    "changed_layers": [],
                    "last_checked": now,
                }
            )
            write_version_json(rec, version_path)
        return {
            "ok": True,
            "dry_run": dry_run,
            "already_up_to_date": True,
            "channel": ch,
            "target_ref": target_ref,
            "changed_layers": {},
            "planned_steps": [],
            "os_base_review": [],
            "warnings": warnings,
        }

    if dry_run:
        has_ts = bool(op.which("timeshift"))
        return {
            "ok": True,
            "dry_run": True,
            "already_up_to_date": False,
            "channel": ch,
            "target_ref": target_ref,
            "snapshot_planned": snapshot_name if has_ts else "",
            "snapshot_status": (
                f"planned ({snapshot_name})" if has_ts else "skipped (timeshift not installed)"
            ),
            "changed_layers": changed_layers,
            "planned_steps": deploy_steps,
            "os_base_review": os_base_review,
            "warnings": warnings,
        }

    # 4. Rollback-first safety: missing `timeshift` OR failed snapshot creation is a hard abort
    #    before `git merge` unless `--allow-no-snapshot` was explicitly passed.
    created_snapshot = ""
    if not op.which("timeshift"):
        if not allow_no_snapshot:
            return {
                "ok": False,
                "dry_run": False,
                "snapshot_failed": True,
                "timeshift_missing": True,
                "error": (
                    "timeshift is not installed; aborting update before git merge. "
                    "Install timeshift or pass --allow-no-snapshot to override."
                ),
                "warnings": warnings,
            }
        warnings.append("timeshift not installed; snapshot bypassed via --allow-no-snapshot.")
    else:
        rc_ts, ts_out, ts_err = op.run_cmd(
            ["sudo", "timeshift", "--create", "--comments", snapshot_name, "--tags", "O"],
            repo,
            180.0,
        )
        if rc_ts == 0:
            created_snapshot = snapshot_name
        else:
            unconfigured_vm = _is_timeshift_unconfigured_output(ts_out, ts_err)
            detail = (ts_err or ts_out or f"rc={rc_ts}").strip()
            if unconfigured_vm:
                reason = (
                    f"Timeshift is installed but unconfigured ({detail}); "
                    "configure a Timeshift rsync target or pass --allow-no-snapshot to proceed without a snapshot."
                )
            else:
                reason = (
                    f"Pre-update Timeshift snapshot '{snapshot_name}' failed ({detail}); "
                    "aborting before git merge. Pass --allow-no-snapshot to override."
                )
            if not allow_no_snapshot:
                return {
                    "ok": False,
                    "dry_run": False,
                    "snapshot_failed": True,
                    "timeshift_unconfigured": unconfigured_vm,
                    "error": reason,
                    "warnings": warnings,
                }
            warnings.append(f"Timeshift snapshot bypassed via --allow-no-snapshot ({detail})")

    # 5. Fast-forward git repo cleanly (never destructive reset; never runs git submodule update on vendor/juno_v2)
    if changed_files:
        rc_merge, _, merge_err = op.run_cmd(["git", "merge", "--ff-only", target_ref], repo, 30.0)
        if rc_merge != 0:
            base_err = merge_err or f"git merge --ff-only {target_ref} failed"
            if created_snapshot:
                rb_info = _attempt_auto_rollback(created_snapshot, op)
                full_err = f"{base_err} | {rb_info['message']}"
            else:
                rb_info = {
                    "attempted": False,
                    "ok": False,
                    "snapshot": "",
                    "message": "Rollback not run (no pre-update snapshot created).",
                }
                full_err = f"{base_err} | {rb_info['message']}"
            return {
                "ok": False,
                "error": full_err,
                "pre_update_snapshot": created_snapshot,
                "rollback": rb_info,
                "warnings": warnings,
            }

    # 6. Execute ONLY deploy steps for changed layers (auto-restoring snapshot if any step fails)
    executed_steps: list[dict[str, Any]] = []
    for step in deploy_steps:
        if step["layer"] == "system-flatpak" and not op.which("flatpak"):
            warnings.append("flatpak not installed; skipping flatpak update.")
            continue
        rc_step, _out_s, err_s = op.run_cmd(step["argv"], repo, 300.0)
        executed_steps.append(
            {
                "layer": step["layer"],
                "argv": step["argv"],
                "returncode": rc_step,
                "error": err_s if rc_step != 0 else "",
            }
        )
        if rc_step != 0:
            base_err = f"Deploy step '{step['layer']}' failed (rc={rc_step}): {err_s}"
            if created_snapshot:
                rb_info = _attempt_auto_rollback(created_snapshot, op)
                full_err = f"{base_err} | {rb_info['message']}"
            else:
                rb_info = {
                    "attempted": False,
                    "ok": False,
                    "snapshot": "",
                    "message": "Rollback not run (no pre-update snapshot created).",
                }
                full_err = f"{base_err} | {rb_info['message']}"
            return {
                "ok": False,
                "error": full_err,
                "pre_update_snapshot": created_snapshot,
                "rollback": rb_info,
                "executed_steps": executed_steps,
                "os_base_review": os_base_review,
                "warnings": warnings,
            }

    # 7. Post-reload health check & version stamp
    new_local = _local_git_info(repo, op)
    shell_ok = bool(op.check_shell_health())
    bridge_ok = bool(op.check_bridge_health())
    if not shell_ok:
        warnings.append("juno-shell-ui daemon not currently active (restart inside niri session).")
    if not bridge_ok:
        warnings.append("juno-bridge /api/health did not return 200 OK.")

    stamped = dict(prev)
    stamped.update(
        {
            "version": new_local["version"] or prev["version"],
            "commit": new_local["short_sha"] or prev["commit"],
            "channel": ch,
            "target_ref": target_ref,
            "remote_commit": new_local["short_sha"],
            "update_available": False,
            "changed_layers": sorted(changed_layers.keys()),
            "last_checked": now,
            "updated_at": now,
            "pre_update_snapshot": created_snapshot or prev.get("pre_update_snapshot", ""),
        }
    )
    write_version_json(stamped, version_path)

    return {
        "ok": True,
        "dry_run": False,
        "already_up_to_date": False,
        "version": stamped["version"],
        "commit": stamped["commit"],
        "channel": ch,
        "target_ref": target_ref,
        "pre_update_snapshot": stamped["pre_update_snapshot"],
        "changed_layers": changed_layers,
        "executed_steps": executed_steps,
        "os_base_review": os_base_review,
        "health": {"shell_ui": shell_ok, "bridge_api": bridge_ok},
        "warnings": warnings,
    }


def get_update_status(
    *,
    repo_root: Path | None = None,
    version_path: Path | None = None,
    ops: UpdateOps | None = None,
) -> dict[str, Any]:
    """Read current version/commit, channel, last checked timestamp, and rollback snapshot."""
    op = ops or UpdateOps()
    repo = resolve_repo_root(repo_root)
    rec = read_version_json(version_path)
    local = _local_git_info(repo, op)
    version = local["version"] or rec["version"]
    commit = local["short_sha"] or rec["commit"]
    return {
        "version": version,
        "commit": commit,
        "channel": rec.get("channel", "stable"),
        "targetRef": rec.get("target_ref", ""),
        "remoteCommit": rec.get("remote_commit", ""),
        "updateAvailable": bool(rec.get("update_available", False)),
        "lastChecked": rec.get("last_checked", ""),
        "updatedAt": rec.get("updated_at", ""),
        "preUpdateSnapshot": rec.get("pre_update_snapshot", ""),
        "changedLayers": list(rec.get("changed_layers") or []),
    }


def run_rollback(
    *,
    snapshot: str | None = None,
    confirm: bool = False,
    dry_run: bool = False,
    version_path: Path | None = None,
    ops: UpdateOps | None = None,
) -> dict[str, Any]:
    """Preview or execute a Timeshift rsync rollback (strictly requires `--confirm`)."""
    op = ops or UpdateOps()
    rec = read_version_json(version_path)
    snap = (snapshot or rec.get("pre_update_snapshot") or "").strip()
    if not snap:
        return {
            "ok": False,
            "executed": False,
            "error": "No pre-update Timeshift snapshot recorded in ~/.config/juno/version.json (pass --snapshot <name>).",
        }

    argv = build_rollback_command(snap)
    if dry_run or not confirm:
        return {
            "ok": True,
            "executed": False,
            "dry_run": dry_run,
            "confirm_required": not confirm,
            "snapshot": snap,
            "command": argv,
        }

    if not op.which("timeshift"):
        return {
            "ok": False,
            "executed": False,
            "snapshot": snap,
            "command": argv,
            "error": "timeshift is not installed on this system.",
        }

    rc, out, err = op.run_cmd(argv, None, 300.0)
    return {
        "ok": rc == 0,
        "executed": True,
        "snapshot": snap,
        "command": argv,
        "returncode": rc,
        "stdout": out,
        "error": err if rc != 0 else "",
    }


def _format_status(st: dict[str, Any]) -> str:
    avail = f"YES ({st['targetRef']} @ {st['remoteCommit']})" if st["updateAvailable"] else "No (up to date)"
    lines = [
        f"Juno OS Cloud Updates ({st['channel']} channel)",
        f"  Version:      {st['version']} ({st['commit'] or 'unknown'})",
        f"  Update avail: {avail}",
        f"  Last checked: {st['lastChecked'] or 'Never'}",
        f"  Last updated: {st['updatedAt'] or 'Never'}",
        f"  Rollback:     {st['preUpdateSnapshot'] or 'None recorded'}",
    ]
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="juno-update",
        description="Juno OS Cloud Updates — rollback-first smart diff updater",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    for name, help_txt in (
        ("check", "Check origin for newer releases via lightweight git ls-remote"),
        ("apply", "Snapshot via Timeshift, fast-forward repo, and redeploy changed layers"),
        ("status", "Show current version, channel, last check, and rollback snapshot"),
        ("rollback", "Preview or restore a pre-update Timeshift rsync snapshot"),
    ):
        p = sub.add_parser(name, help=help_txt)
        p.add_argument("--dry-run", action="store_true", help="Report planned actions without making changes")
        p.add_argument("--json", action="store_true", help="Emit JSON output")
        p.add_argument("--repo", default=None, help="Path to Juno OS git repository")
        if name in ("check", "apply"):
            p.add_argument("--channel", choices=VALID_CHANNELS, default="stable", help="Update channel")
        if name == "apply":
            p.add_argument("--with-system", action="store_true", help="Also upgrade Debian apt & Flatpak packages")
            p.add_argument(
                "--allow-no-snapshot",
                action="store_true",
                help="Proceed with update even if pre-update Timeshift snapshot creation fails",
            )
        if name == "rollback":
            p.add_argument("--snapshot", default=None, help="Specific Timeshift snapshot name")
            p.add_argument("--confirm", action="store_true", help="Required to execute timeshift --restore")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.subcommand == "status":
        st = get_update_status(repo_root=args.repo)
        print(json.dumps(st, indent=2) if args.json else _format_status(st))
        return 0

    if args.subcommand == "check":
        res = check_for_updates(channel=args.channel, dry_run=args.dry_run, repo_root=args.repo)
        if args.json:
            print(json.dumps(res, indent=2))
        elif not res["ok"]:
            print(f"[juno-update] Check failed: {res['error']}", file=sys.stderr)
            return 1
        elif res["update_available"]:
            print(
                f"Update available on '{res['channel']}' channel: "
                f"{res['commit']} -> {res['target_ref']} ({res['remote_commit']})"
            )
            if res.get("note"):
                print(f"  Note: {res['note']}")
        else:
            print(f"Juno OS is up to date ({res['version']} @ {res['commit']}, channel={res['channel']}).")
        return 0

    if args.subcommand == "apply":
        res = apply_updates(
            channel=args.channel,
            with_system=args.with_system,
            dry_run=args.dry_run,
            allow_no_snapshot=args.allow_no_snapshot,
            repo_root=args.repo,
        )
        if args.json:
            print(json.dumps(res, indent=2))
        elif not res["ok"]:
            print(f"[juno-update] Apply failed: {res['error']}", file=sys.stderr)
            return 1
        elif res.get("already_up_to_date"):
            print(f"Already up to date with {res['target_ref']}.")
        elif res.get("dry_run"):
            print(f"[DRY-RUN] Target: {res['target_ref']} (channel={res['channel']})")
            print(f"[DRY-RUN] Pre-update snapshot: {res['snapshot_planned']}")
            print(f"[DRY-RUN] Changed layers: {', '.join(sorted(res['changed_layers'].keys())) or 'none'}")
            for s in res["planned_steps"]:
                print(f"  - [{s['layer']}] {' '.join(s['argv'])}")
            if res["os_base_review"]:
                print("[REVIEW REQUIRED] os-base/** files changed (never silently overwritten):")
                for f in res["os_base_review"]:
                    print(f"  * {f}")
        else:
            print(f"Updated Juno OS to {res['version']} ({res['commit']}).")
            if res.get("pre_update_snapshot"):
                print(f"  Rollback snapshot: {res['pre_update_snapshot']}")
            if res.get("os_base_review"):
                print("\n[REVIEW REQUIRED] os-base/** files changed — review and apply manually:")
                for f in res["os_base_review"]:
                    print(f"  * {f}")
            for w in res.get("warnings") or []:
                print(f"  [WARN] {w}")
        return 0

    if args.subcommand == "rollback":
        res = run_rollback(
            snapshot=args.snapshot,
            confirm=args.confirm,
            dry_run=args.dry_run,
        )
        if args.json:
            print(json.dumps(res, indent=2))
        elif not res["ok"]:
            print(f"[juno-update] Rollback failed: {res['error']}", file=sys.stderr)
            return 1
        elif not res["executed"]:
            print(f"[PREVIEW] Rollback snapshot: {res['snapshot']}")
            print(f"  Command: {' '.join(res['command'])}")
            if res.get("confirm_required"):
                print("  Pass --confirm to execute `timeshift --restore`.")
        else:
            print(f"Timeshift restore completed for snapshot '{res['snapshot']}'.")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
