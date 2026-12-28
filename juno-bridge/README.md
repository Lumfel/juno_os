# `juno-bridge/` — Frameless Multi-Window Juno v2 Wrapper & Shared FastAPI Daemon

> **Owner**: Solo Antigravity Mode — Antigravity owns all folders (Gemini Neon High plans, designs, and audits; Gemini Helium executes).
> **Primary Source of Truth**: Read-only `vendor/juno_v2` (see `docs/juno_v2_feature_inventory.md`).

## Purpose
`juno-bridge/` runs the existing Juno v2 productivity suite (Svelte 5 + FastAPI) natively on Juno OS inside lightweight frameless Tauri/WebKitGTK windows that share **one** local loopback FastAPI process — preserving 1-to-1 parity with Juno v2 without rewriting Juno v2 in Rust or modifying `vendor/juno_v2`.

## Planned Directory Layout (Phase 2)
```text
juno-bridge/
├── README.md                  # Architecture, ownership & parity contract (Phase 0)
├── schemas/
│   └── bridge.toml            # Canonical ~/.config/juno/bridge.toml schema (Phase 0)
├── daemon/                    # Single shared Linux FastAPI launcher importing read-only vendor/juno_v2
├── scripts/                   # Out-of-tree Svelte build helper (writes to juno-bridge/dist/, never vendor/)
├── tauri/                     # Frameless WebKitGTK multi-window shell + window.pywebview.api preload shim
└── dist/                      # Out-of-tree compiled frontend assets (gitignored at build time)
```

## Schema Contract
| Repo Schema | Device Path | Edited By | Consumed By |
|---|---|---|---|
| `schemas/bridge.toml` | `~/.config/juno/bridge.toml` | Bridge defaults / `shell-rust/` edition sync | Shared FastAPI daemon & frameless Tauri/WebKitGTK wrapper |

## Critical Integration Contracts (from Phase 0 `vendor/juno_v2` Audit)
1. **Zero Writes to `vendor/juno_v2`**:
   - Import `backend.api.create_app` from read-only `vendor/juno_v2` via `PYTHONPATH`.
   - Inject Linux-safe XDG user directories into `create_app(...)` (`~/.local/share/juno/...`, `~/Music/Juno`, and `~/Juno/{Word,Slides,Gallery}`) so SQLite WAL databases, uploads, media, receipts, and models are never written inside `vendor/juno_v2`.
   - Build `vendor/juno_v2/frontend` **out-of-tree** into `juno-bridge/dist/frontend` (because `vendor/juno_v2/frontend/dist/` is not committed in the submodule).
2. **Single Shared Local FastAPI Backend**:
   - Bind strictly to `127.0.0.1` (loopback only; `allow_lan = false` by default).
   - If `port = 0`, pick an ephemeral free loopback port and publish it in `$XDG_RUNTIME_DIR/juno-bridge.json`; otherwise bind to pinned port `8000`.
   - Multiple simultaneous Juno Word, Slides, Gallery, Chat, Tasks & Gantt (`workspace`), Ledger, Storyboard, Study, Piano Studio, and Translator windows connect to the exact same local FastAPI instance to stay within RAM budgets (~0.8–1.1 GB for Word + Slides).
3. **Same-Origin CSRF Compliance**:
   - `vendor/juno_v2/backend/api/server.py` enforces `TrustedHostMiddleware` (`127.0.0.1`, `localhost`) and exact `scheme + host + port` `Origin` matching on all mutations.
   - Each WebKitGTK/Tauri window loads directly from `http://127.0.0.1:<port>/` and triggers `window.dispatchEvent(new CustomEvent('juno:navigate-studio', { detail: { page } }))` so all mutations pass CSRF validation cleanly.
4. **Frameless Monochrome Liquid Glass Controls & `pywebview` Shim**:
   - Replace Windows `app_desktop.py` with a Wayland-native preload shim exposing `window.pywebview.api` (`get_window_state`, `minimize`, `toggle_maximize`, `set_title`, `close`, `quit_app`, `hide_to_tray`, `set_close_to_tray`, `configure_cross_app_dictation`, `paste_to_previous_window`).
   - Window titlebars use flat monochrome Liquid Glass controls (`-`, `[]`, `x`) matching the Control Panel — zero macOS 3-color traffic lights, `0.8px` borders, `1.25px` thin line glyphs, zero bouncy overshoot.
   - Closing an individual app window destroys only that window; the shared FastAPI daemon stays running until session logout or explicit full shutdown (with clean SQLite `PRAGMA wal_checkpoint(TRUNCATE)`).
5. **1-to-1 Theme Sync, 3D Suspension & Celeron Compact Enforcement**:
   - Theme changes (`PUT /api/settings/theme`) synchronize immediately across all open bridge windows and `shell-rust/` (10 canonical `ThemeKey`s; Clam & Pearl emblem remains locked to Cool Ambient `#5a5fd6`/`#b6c0ff`).
   - Inactive, blurred, or hidden windows rely on Juno v2's `engineScheduler.ts` plus explicit WebKitGTK visibility notifications to suspend Three.js, `particleStage`, and ambient canvases and drop GPU usage to 0%.
   - Under `celeron_compact` (read from `~/.config/juno/shell.toml`), the bridge forces `particles_3d_enabled = false`, `bg_3d_mode = "none"`, `ambient = false`, compact single-pane layout, and launches Juno Gallery in zero-3D **Closet** mode with planar reflections off.

## Security & Validation
- Zero hardcoded passwords, API keys, or LAN auth tokens in `juno-bridge/` (if a user ever opts into LAN mode outside defaults, `JUNO_LAN_AUTH_TOKEN` is supplied strictly via runtime environment and must be `>= 24` chars per `server.py`).
- Validate `schemas/bridge.toml` with Python `tomllib`.
- Mandatory Gemini Neon (High) phase audit recorded in `tickets/audit_report.md` before advancing to Phase `N+1`.
