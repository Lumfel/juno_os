#!/usr/bin/env python3
"""Juno OS 1.0 — Single Shared Loopback FastAPI Daemon (`juno-bridge-daemon`).

Wraps read-only `vendor/juno_v2/backend/api/server.py` strictly on `127.0.0.1`,
injecting Linux XDG writable directories and out-of-tree compiled Svelte assets
with ZERO writes inside `vendor/juno_v2`.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sys
from typing import Any

# Allow direct script execution (`python juno-bridge/daemon/juno_bridge_daemon.py`)
_BRIDGE_ROOT = Path(__file__).resolve().parents[1]
if str(_BRIDGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_ROOT))

from daemon.config import (  # noqa: E402
    BridgeRuntimeConfig,
    VALID_THEMES,
    hardware_profile_settings_patch,
    load_bridge_config,
    sync_theme_to_shell_toml,
    validate_loopback_host,
)


def pick_bind_port(host: str, requested_port: int) -> int:
    """Return `requested_port` if non-zero, else select a free ephemeral loopback port."""
    if requested_port > 0:
        return requested_port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def seed_music_dir_readonly(vendor_dir: Path, target_music_dir: Path) -> int:
    """Copy bundled starter tracks read-only from `vendor/juno_v2/music` if target is empty."""
    src_music = vendor_dir / "music"
    if not src_music.is_dir():
        return 0
    target_music_dir.mkdir(parents=True, exist_ok=True)
    if any(target_music_dir.iterdir()):
        return 0
    copied = 0
    for item in src_music.iterdir():
        if item.is_file():
            shutil.copy2(item, target_music_dir / item.name)
            copied += 1
    return copied


def write_runtime_state(state_path: Path, payload: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, state_path)


def remove_runtime_state(state_path: Path) -> None:
    try:
        if state_path.is_file():
            state_path.unlink()
    except OSError:
        pass


def apply_startup_sync(app: Any, cfg: BridgeRuntimeConfig) -> None:
    """Sync active shell theme and hardware-profile 3D overrides into Juno v2 SQLite."""
    services = getattr(app.state, "services", None)
    if services is None:
        return
    db = services.db

    if cfg.theme_sync_enabled and cfg.active_theme in VALID_THEMES:
        db.set_setting("theme", cfg.active_theme)

    core_patch, gallery_patch = hardware_profile_settings_patch(cfg.effective_edition)
    for key, val in core_patch.items():
        db.set_setting(key, val)

    if gallery_patch:
        current_raw = db.get_setting("gallery_settings", {})
        current = current_raw if isinstance(current_raw, dict) else {}
        merged = {**current, **gallery_patch}
        db.set_setting("gallery_settings", merged)


def register_bridge_status_route(app: Any, handler: Any) -> None:
    """Register `/api/bridge/status` ahead of any SPA catch-all/static mount route."""
    app.add_api_route("/api/bridge/status", handler, methods=["GET"])
    routes = getattr(getattr(app, "router", None), "routes", None)
    if isinstance(routes, list) and len(routes) > 1:
        status_route = routes.pop()
        routes.insert(0, status_route)


def build_bridge_app(cfg: BridgeRuntimeConfig, bound_port: int) -> Any:
    """Import read-only `vendor/juno_v2` backend, inject XDG paths, and attach bridge hooks."""
    vendor_dir = cfg.vendor_juno_v2_dir
    if not (vendor_dir / "backend" / "api" / "server.py").is_file():
        raise FileNotFoundError(
            f"Read-only vendor/juno_v2 backend not found at: {vendor_dir}"
        )

    cfg.xdg_paths.ensure_dirs()
    seed_music_dir_readonly(vendor_dir, cfg.xdg_paths.music_dir)

    if str(vendor_dir) not in sys.path:
        sys.path.insert(0, str(vendor_dir))

    import backend.api.server as juno_server  # type: ignore[import-not-found]

    # Point FRONTEND_DIST to our out-of-tree compiled Svelte bundle in memory ONLY
    # (zero edits and zero writes inside vendor/juno_v2).
    juno_server.FRONTEND_DIST = cfg.frontend_dist_dir

    app = juno_server.create_app(
        mode="desktop",
        db_path=cfg.xdg_paths.db_path,
        dictionary_db_path=cfg.xdg_paths.dictionary_db_path,
        music_dir=cfg.xdg_paths.music_dir,
        gallery_dir=cfg.xdg_paths.gallery_dir,
        media_dir=cfg.xdg_paths.media_dir,
        receipts_dir=cfg.xdg_paths.receipts_dir,
        whisper_dir=cfg.xdg_paths.whisper_dir,
        tts_dir=cfg.xdg_paths.tts_dir,
        reminder_interval_s=cfg.reminder_interval_s,
        allow_lan=False,
    )

    apply_startup_sync(app, cfg)

    @app.middleware("http")
    async def sync_theme_back_to_shell(request: Any, call_next: Any) -> Any:
        response = await call_next(request)
        if not cfg.theme_sync_enabled or response.status_code >= 400:
            return response
        method = request.method.upper()
        path = request.url.path or ""
        if (method == "PUT" and path == "/api/settings/theme") or (
            method == "PATCH" and path == "/api/settings"
        ):
            services = getattr(app.state, "services", None)
            if services is not None:
                new_theme = str(services.db.get_setting("theme", cfg.active_theme)).strip().lower()
                if new_theme in VALID_THEMES and new_theme != cfg.active_theme:
                    cfg.active_theme = new_theme
                    sync_theme_to_shell_toml(new_theme, cfg.shell_config_path)
        return response

    def bridge_status() -> dict[str, Any]:
        return {
            "ok": True,
            "host": cfg.host,
            "port": bound_port,
            "pid": os.getpid(),
            "url": f"http://{cfg.host}:{bound_port}",
            "hardware_profile": cfg.hardware_profile_name,
            "edition": cfg.effective_edition,
            "theme": cfg.active_theme,
            "engines_3d_enabled": cfg.engines_3d_enabled,
            "suspend_3d_on_blur": cfg.suspend_3d_on_blur,
            "suspend_3d_on_hidden": cfg.suspend_3d_on_hidden,
            "frontend_ready": (cfg.frontend_dist_dir / "index.html").is_file(),
            "frontend_dist": str(cfg.frontend_dist_dir),
            "vendor_readonly": str(cfg.vendor_juno_v2_dir),
            "xdg_paths": cfg.xdg_paths.as_dict(),
        }

    # Prepend BEFORE vendor/juno_v2's /{full_path:path} SPA catch-all route
    register_bridge_status_route(app, bridge_status)

    return app


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Juno OS Phase 3 — Single Shared Loopback FastAPI Daemon"
    )
    parser.add_argument("--config", type=Path, default=None, help="Path to bridge.toml")
    parser.add_argument("--host", type=str, default=None, help="Bind host (must be loopback)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (0 = ephemeral)")
    parser.add_argument("--vendor-dir", type=Path, default=None, help="Read-only vendor/juno_v2 dir")
    parser.add_argument(
        "--frontend-dist", type=Path, default=None, help="Out-of-tree frontend dist dir"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve configuration & paths, validate loopback security, and exit without starting",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_bridge_config(bridge_config_path=args.config)

    if args.host is not None:
        cfg.host = validate_loopback_host(args.host, allow_lan=False)
    if args.port is not None:
        cfg.port = args.port
    if args.vendor_dir is not None:
        cfg.vendor_juno_v2_dir = args.vendor_dir.resolve()
    if args.frontend_dist is not None:
        cfg.frontend_dist_dir = args.frontend_dist.resolve()

    summary = {
        "mode": "dry-run" if args.dry_run else "live",
        "host": cfg.host,
        "port": cfg.port,
        "allow_lan": False,
        "hardware_profile": cfg.hardware_profile_name,
        "effective_edition": cfg.effective_edition,
        "engines_3d_enabled": cfg.engines_3d_enabled,
        "active_theme": cfg.active_theme,
        "vendor_juno_v2_dir": str(cfg.vendor_juno_v2_dir),
        "frontend_dist_dir": str(cfg.frontend_dist_dir),
        "frontend_ready": (cfg.frontend_dist_dir / "index.html").is_file(),
        "runtime_state_file": str(cfg.runtime_state_file),
        "xdg_paths": cfg.xdg_paths.as_dict(),
    }

    if args.dry_run:
        print(json.dumps(summary, indent=2))
        return 0

    import uvicorn  # type: ignore[import-not-found]

    bound_port = pick_bind_port(cfg.host, cfg.port)
    app = build_bridge_app(cfg, bound_port)

    runtime_payload = {
        "host": cfg.host,
        "port": bound_port,
        "url": f"http://{cfg.host}:{bound_port}",
        "pid": os.getpid(),
        "edition": cfg.effective_edition,
        "hardware_profile": cfg.hardware_profile_name,
        "theme": cfg.active_theme,
    }
    write_runtime_state(cfg.runtime_state_file, runtime_payload)

    def _handle_sig(_signum: int, _frame: Any) -> None:
        remove_runtime_state(cfg.runtime_state_file)
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _handle_sig)

    try:
        uvicorn.run(
            app,
            host=cfg.host,
            port=bound_port,
            log_level="info",
            access_log=False,
        )
    finally:
        remove_runtime_state(cfg.runtime_state_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
