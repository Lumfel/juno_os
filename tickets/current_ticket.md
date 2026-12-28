# Ticket: Phase 3 — Juno v2 App Bridge (`juno-bridge/`)

- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)
- **Executor**: **Gemini Helium** (parallel execution inside `juno-bridge/`)
- **Planner & Auditor**: **Gemini Neon (High)** (mandatory phase-end self-audit in `tickets/audit_report.md`)
- **Git Branch**: `phase-3-juno-bridge` (never commit directly to `main`)
- **Phase Gate**: **UNLOCKED** — Phase 2 (`shell-rust/`) final sign-off recorded as `PASS` in `tickets/audit_report.md`.
- **Primary Source of Truth**: Read-only `vendor/juno_v2` (see `docs/juno_v2_feature_inventory.md` & `juno-bridge/README.md`)
- **Owned Folder Scope**: `juno-bridge/` (plus updating checkboxes in `tickets/current_ticket.md` and writing `tickets/handoff.md`)

---

## Objective
Build `juno-bridge/` to run the existing Juno v2 productivity suite (Svelte 5 + FastAPI) natively on Debian 13.8 + `niri` Wayland inside lightweight frameless monochrome Liquid Glass app windows sharing **one** local loopback FastAPI daemon — with **zero writes** to `vendor/juno_v2`, 1-to-1 theme & Settings sync with `shell-rust/`, 3D engine suspension on inactive windows, and automatic Celeron Compact overrides.

---

## Target Files (Create / Edit Only Inside `juno-bridge/`)
1. `juno-bridge/daemon/juno_bridge_daemon.py`
   - Single shared local FastAPI/Uvicorn daemon importing `backend.api.server.create_app` from read-only `vendor/juno_v2` via `PYTHONPATH`.
   - Reads `~/.config/juno/bridge.toml` (falling back to `juno-bridge/schemas/bridge.toml`) and `/etc/juno/hardware-profile.toml` + `~/.config/juno/shell.toml`.
   - Enforces **strict loopback-only binding** (`127.0.0.1`, `allow_lan = false`, `TrustedHostMiddleware` + same-origin CSRF intact; if `port = 0`, selects an ephemeral free loopback port and publishes `{host, port, pid, url}` to `$XDG_RUNTIME_DIR/juno-bridge.json`).
   - Injects Linux-safe XDG writable paths into `create_app(...)`:
     - `db_path`: `~/.local/share/juno/data/juno.db`
     - `dictionary_db_path`: `~/.local/share/juno/data/dictionary.db`
     - `music_dir`: `~/Music/Juno` (non-destructively seeded read-only from `vendor/juno_v2/music` if empty)
     - `gallery_dir`: `~/Juno/Gallery`
     - `media_dir`: `~/.local/share/juno/media`
     - `receipts_dir`: `~/.local/share/juno/receipts`
     - `whisper_dir`: `~/.local/share/juno/models/whisper`
     - `tts_dir`: `~/.local/share/juno/models/tts`
     - `word_exports_dir`: `~/Juno/Word`
     - `slides_exports_dir`: `~/Juno/Slides`
   - Serves the out-of-tree compiled Svelte frontend from `juno-bridge/dist/frontend`.
   - On clean exit/SIGTERM, runs SQLite `PRAGMA wal_checkpoint(TRUNCATE)` and removes stale runtime state JSON.
   - Enforces **Celeron Compact** overrides on startup when active edition is `celeron_compact`: `particles_3d_enabled = false`, `bg_3d_mode = "none"`, `ambient = false`, and Gallery `raytrace_enabled = false` / default Closet mode.
2. `juno-bridge/scripts/build-frontend-out-of-tree.sh` (`#!/usr/bin/env bash`, `set -euo pipefail`, LF-only, `--dry-run`)
   - Copies `vendor/juno_v2/frontend` into a clean temporary staging directory (outside `vendor/juno_v2`), runs `npm ci` / `npm run build`, and writes the compiled SPA bundle to `juno-bridge/dist/frontend` with **zero writes** inside `vendor/juno_v2`.
3. `juno-bridge/wrapper/` (Frameless GTK4/WebKitGTK or Tauri multi-window app launcher: `juno-app`)
   - Launches frameless monochrome Liquid Glass app windows for Juno v2 studios (`chat`, `word`, `slides`, `gallery`, `piano`, `workspace`, `ledger`, `storyboard`, `study`, `translator`) — supporting multiple simultaneous windows for `word`, `slides`, and `storyboard` sharing the single loopback daemon.
   - Loads directly from `http://127.0.0.1:<port>/` (preserving same-origin CSRF) and injects:
     - `window.pywebview.api` preload shim (`get_window_state`, `minimize`, `toggle_maximize`, `set_title`, `close`, `quit_app`, `hide_to_tray`, `set_close_to_tray`, `configure_cross_app_dictation`, `paste_to_previous_window`).
     - Automatic `window.dispatchEvent(new CustomEvent('juno:navigate-studio', { detail: { page } }))` on load so each window opens directly to its target studio.
     - Window blur/hide visibility hooks suspending Three.js, `particleStage`, and ambient canvases on inactive windows (0% idle GPU) + audio pause hooks (`juno:pause-audio` / `juno:shutdown-audio`).
     - Flat `0.8px` smoked Liquid Glass titlebar with monochrome `-`, `[]`, `x` controls (zero macOS traffic lights) and locked Cool Ambient Clam & Pearl SVG (`#5a5fd6` / `#b6c0ff`).
     - Closing an individual window destroys only that window; the shared FastAPI daemon stays alive (`shutdown_on_window_close = false`).
4. `juno-bridge/scripts/build-in-vm.sh` (`#!/usr/bin/env bash`, `set -euo pipefail`, LF-only, `--dry-run`)
   - Debian 13.8 setup/install script creating a clean Python venv (`~/.local/share/juno/bridge-venv`) with Juno v2's Linux backend deps (excluding Windows-only `pywebview`/`pystray`), building the out-of-tree frontend, installing `/usr/local/bin/juno-bridge-daemon` and `/usr/local/bin/juno-app`, and seeding `~/.config/juno/bridge.toml`.
5. `juno-bridge/tests/test_bridge_daemon.py`
   - Unit tests verifying `bridge.toml` loading, Linux XDG path resolution, loopback-only enforcement, Celeron Compact setting overrides, and zero writes to `vendor/juno_v2`.

---

## Implementation Checklist
- [ ] Implement `juno-bridge/daemon/juno_bridge_daemon.py` (loopback-only FastAPI launcher, XDG path injection, Celeron Compact overrides, WAL checkpoint).
- [ ] Implement `juno-bridge/scripts/build-frontend-out-of-tree.sh` (`bash -n` + `--dry-run`, zero writes to `vendor/juno_v2`).
- [ ] Implement frameless monochrome Liquid Glass multi-window wrapper (`juno-bridge/wrapper/`) with `window.pywebview.api` shim, `juno:navigate-studio` routing, theme sync, and blur/hide 3D suspension.
- [ ] Implement `juno-bridge/scripts/build-in-vm.sh` (`bash -n` + `--dry-run`) and `juno-bridge/tests/test_bridge_daemon.py`.
- [ ] Run local syntax, pytest, TOML, LF, and security checks and write `tickets/handoff.md`.
- [ ] Verify live in Debian 13.8 VirtualBox VM (`juno-bridge-daemon` + simultaneous `juno-app word` / `slides` / `chat` / `gallery` / `piano` windows under `niri` Wayland).

---

## Acceptance Checks
1. **Zero Writes to `vendor/juno_v2`**: `git -C vendor/juno_v2 status --short` stays empty before and after out-of-tree frontend build and daemon startup.
2. **Loopback & Security**: Daemon binds strictly to `127.0.0.1` (`allow_lan = false`), same-origin CSRF stays active, zero hardcoded passwords/API keys/LAN tokens.
3. **Multi-Window & Chrome**: Multiple simultaneous `word`/`slides` windows share one FastAPI PID, render flat `0.8px` monochrome `-`, `[]`, `x` controls, and suspend 3D/ambient loops when unfocused.
4. **Celeron Compact Parity**: Under `celeron_compact`, 3D particles/ambient canvases are disabled and Gallery defaults to zero-3D Closet mode.
5. **Repo Hygiene**: All `.sh` scripts pass `bash -n` and `--dry-run`, Python tests pass, LF line endings only, zero `.bat` files.

---

## Out of Scope (Do Not Touch in Phase 3)
- **Never edit** `vendor/juno_v2`, `G:\june\juno_v2`, or `/mnt/g/june/juno_v2`.
- Do **not** modify `os-base/` or `shell-rust/` (Phase 4 handles `juno-lock` smoked glass polish, `Plymouth`/`greetd` integration, and Terminal chrome).
- Do **not** flash External Drive 2 (Phase 5).
