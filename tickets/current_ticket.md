# Ticket: Phase 2 — Thin Rust Liquid Glass Desktop Shell (`shell-rust/`)

- **Operating Mode**: Solo Antigravity Mode (Codex CLI retired)
- **Executor**: **Gemini Helium** (parallel execution inside `shell-rust/`)
- **Planner & Auditor**: **Gemini Neon (High)** (mandatory phase-end self-audit in `tickets/audit_report.md`)
- **Git Branch**: `phase-2-shell-rust-liquid-glass` (never commit directly to `main`)
- **Phase Gate**: **UNLOCKED** — Phase 1 final sign-off recorded as `PASS` in `tickets/audit_report.md` (all Phase 1 checkboxes `[x]` in `phase.md`).
- **Owned Folder Scope**: `shell-rust/` (plus updating checkboxes in `tickets/current_ticket.md` and writing `tickets/handoff.md`)

> Note on sequence: Per owner directive following Phase 1 sign-off, this ticket targets **`shell-rust/`** (Liquid Glass desktop shell, 6.90s boot + PAM lockscreen, Command Panel shell chrome, notifications, `jn` CLI, and Devifer workbench) as the active Phase 2 workspace deliverable. Juno v2 FastAPI/Tauri bridge (`juno-bridge/`) remains cleanly decoupled for its dedicated milestone.

---

## Objective
Build the Rust workspace inside `shell-rust/` delivering Juno OS's thin, architectural Liquid Glass desktop shell over Wayland `wlr-layer-shell` (paired with `niri v25.02`), honoring every visual, security, edition, and schema invariant in `rules.md`, `shell-rust/README.md`, and `shell-rust/schemas/*.toml`.

---

## Target Files & Crates (Create / Edit Only Inside `shell-rust/`)
1. `shell-rust/Cargo.toml` — Workspace manifest pinning shared dependencies (`serde`, `toml`, `thiserror`, `tracing`, Wayland/`wlr-layer-shell` UI stack: `iced` or `Slint` + `smithay-client-toolkit`).
2. `shell-rust/crates/juno-theme/`
   - Canonical 10 Juno themes (`paul`, `warm`, `golden`, `far`, `cool`, `sill`, `paris`, `mirage`, `lantern`, `cherry`) matching `docs/juno_v2_feature_inventory.md`.
   - Authentic **Clam & Pearl emblem** locked to Cool Ambient colors (`#5a5fd6` pearl, `#b6c0ff` shell) across all 10 themes.
   - Immutable architectural tokens: `0.8px` translucent glass border, `1.25px` thin line glyphs, monochrome flat window controls (`-`, `[]`, `x`), **zero bouncy/overshoot animations** (`ease-out-cubic` / `ease-out-quad` / flat settles).
3. `shell-rust/crates/juno-config/`
   - Typed TOML loaders & atomic savers matching `shell-rust/schemas/{boot,shell,commands,devifer-notes}.toml`.
   - Hardware profile reader (`/etc/juno/hardware-profile.toml` -> `~/.config/juno/hardware-profile.toml`) enforcing automatic **Celeron Compact** overrides (disables canvas waves, 3D loops, video wallpaper loops, wave washes, and simplifies boot splash).
4. `shell-rust/crates/juno-layer-shell/`
   - `wlr-layer-shell` 4-side dockable taskbar (`bottom | top | left | right`, collapsing text labels into a thin icon rail when docked vertically).
   - Right-click Desktop Context Menu -> **Display sub-dropdown** (Desktop icons on/off & size, Desktop clock toggle, External monitor mode `extend | mirror`, Taskbar dock edge).
   - Built-in native Photo (`.png`, `.jpg`, `.jpeg`, `.webp`) & Video (`.mp4`, `.webm`) wallpaper layer (auto-pause on fullscreen/maximized/battery saver; static photo/theme default on Celeron).
5. `shell-rust/crates/juno-control-panel/` & `shell-rust/crates/juno-productivity/`
   - Control Panel shell chrome: Golden Ratio (`1 : 1.618`) Liquid Waves Fibonacci slab on Full/Victus vs. Compact single-tier layout on Celeron.
   - **Settings gear strictly inside Control Panel top bar** (never on taskbar, desktop icons, or right-click menu).
   - `Settings -> Command Panel` (orientation `original | central | top_center`, edition `full_victus | celeron_compact`, style `liquid_waves | empty_glass`).
   - `Settings -> Boot Settings` (`final_landing_theme`, `owner_display_name`, `slingshot_tension`, `wave_energy`, persisted to `~/.config/juno/boot.toml`).
   - `Super_L` Sliding Glass Productivity Panel hook (`juno-shell --toggle-panel`).
6. `shell-rust/crates/juno-boot-lock/`
   - Finalized **6.90s (`<7s`) Boot Sequence** driven by `~/.config/juno/boot.toml`:
     - `0.00–1.30s`: Clam & Pearl slingshot appear, pull back, launch off-screen.
     - `1.30–4.30s` (exact `3.0s`): Uncluttered 10-theme bottom-to-top liquid wave cascade with small trailing wave lines (zero logo/wordmark/theme pill/progress bar on screen), ending on `final_landing_theme`.
     - `4.30–6.20s`: Centered sequential typing `"Welcome" -> "To" -> "JUNO" -> [Owner Name]`.
     - `6.20–6.90s`: Smooth fade into the Liquid Glass lockscreen.
   - Liquid Glass PAM lockscreen (`greetd` / Linux PAM only — **zero hardcoded passwords**, animated pearl-dot passphrase entry, invalid-entry tremor shimmer, liquid wave unlock sweep; simplified static splash on Celeron Compact).
7. `shell-rust/crates/juno-notifications/`
   - Native `org.freedesktop.Notifications` integration + Devifer reminder/ISO-8601 deadline polling daemon (`check_interval_s = 60`, lead offsets `[1440, 60, 15]`, respect DND & fullscreen quiet mode).
   - Whole-panel **Boot Command Panel Dev Notes takeover** overlay (click any note card -> launch Devifer on that `project_id`; dismiss -> reveal Command Panel).
8. `shell-rust/crates/juno-terminal/`
   - Flat theme-synced Terminal window with staggered output micro pop-out (`75ms`) and rounded liquid wave progress bar (`border-radius: 999px`).
   - `jn` CLI reading `~/.config/juno/commands.toml` with `? Guide`, filter-as-you-type Auto-Search, Tab autocomplete:
     - `jn /dev git` — local code projects under `scan_roots`, active git branches, GitHub remote URLs.
     - `jn /apg` — installed/configured AI APIs & local providers (**mandatory non-disableable secret redaction**; probe env var names for presence only, never print raw keys/tokens).
     - `jn /devifer` — launches Devifer workbench.
9. `shell-rust/crates/juno-devifer/`
   - VS Code-style 3-pane Liquid Glass code-project workbench:
     - **Left Pane**: per-project Dev Notes, reminders, and ISO-8601 deadlines (persisted to `~/.local/share/juno/devifer/notes.toml`).
     - **Center Pane**: project overview/files + Default Editor / Open With dropdown (reading `[[dev_projects.editors]]` from `commands.toml`).
     - **Right Pane**: Recently Saved / Recently Opened + All Project Folders with descriptions.

---

## Implementation Checklist
- [ ] Scaffold `shell-rust/Cargo.toml`, `crates/juno-theme/`, and `crates/juno-config/` with schema parity & Celeron Compact unit tests.
- [ ] Implement `crates/juno-layer-shell/` (4-side taskbar, Display sub-dropdown, native photo/video wallpaper layer).
- [ ] Implement `crates/juno-control-panel/` & `crates/juno-productivity/` (Golden Ratio vs. Compact chrome, Settings-only gear, `Super_L` toggle IPC).
- [ ] Implement `crates/juno-boot-lock/` (6.90s boot timeline state machine + PAM lockscreen UI without hardcoded credentials).
- [ ] Implement `crates/juno-notifications/` (desktop notifications, deadline evaluator, Boot Command Panel Dev Notes takeover).
- [ ] Implement `crates/juno-terminal/` (`jn` CLI, `? Guide`, Auto-Search, `jn /dev git`, redacted `jn /apg`, `jn /devifer`).
- [ ] Implement `crates/juno-devifer/` (3-pane workbench + Default Editor / Open With dropdown).
- [ ] Run `cargo check`, `cargo test`, `cargo clippy`, security/LF checks, and write `tickets/handoff.md`.

---

## Acceptance Checks
1. **Build & Tests**: `cargo check --workspace`, `cargo test --workspace`, and `cargo clippy --workspace -- -D warnings` pass with `0` errors.
2. **Schema Parity**: Unit tests verify `juno-config` loads all 4 repo schemas (`shell-rust/schemas/*.toml`) losslessly.
3. **Security & Redaction**: Zero hardcoded passwords, PINs, PAM hashes, or raw API keys anywhere in `shell-rust/`; `jn /apg` unit tests prove secrets are always redacted.
4. **Two-Edition & Visual Discipline**: Unit tests confirm `celeron_compact` disables waves, 3D/ambient loops, video loops, and wave washes; Clam & Pearl colors stay locked to `#5a5fd6` / `#b6c0ff` across all 10 themes; zero bouncy/overshoot curves.
5. **Repo Hygiene**: Zero `.bat` files anywhere, LF line endings only, and `vendor/juno_v2` completely unmodified.
6. **Strict Scope**: Only `shell-rust/`, `tickets/current_ticket.md`, and `tickets/handoff.md` modified in Phase 2 implementation.

---

## Out of Scope (Do Not Touch in Phase 2)
- **Never edit** `vendor/juno_v2`, `G:\june\juno_v2`, or `/mnt/g/june/juno_v2`.
- Do **not** modify `juno-bridge/` (separate FastAPI/Tauri wrapper milestone).
- Do **not** modify `os-base/` provisioning scripts unless a separate integration ticket requests replacing the Phase 1 `juno-shell` / `juno-terminal` shims.
- Do **not** flash External Drive 2 (Phase 5).
